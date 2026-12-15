from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from itertools import chain
from typing import Any, NamedTuple, cast
from uuid import UUID

from django.db.models import QuerySet
from rest_framework.request import Request

from apps.accounts.models import Account, AccountSnapshot
from apps.api.context import workspace
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    instrument_calculation_row,
    stock_split_calculation_rows,
)
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.projection import identifier, number
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.api.sharing import (
    market_scope_for_workspace,
    visible_accounts_for_workspace,
    visible_market_rows_for_workspace,
)
from apps.api.transaction_projection import (
    calculation_identifier_scheme,
    history_calculation_row,
)
from apps.common.summary_preferences import (
    SUMMARY_SOURCE_KEYS,
    effective_summary_sources,
)
from apps.market_data.fx import (
    CurrencyConversionError,
    normalize_currency,
    rate_to_base,
)
from apps.market_data.models import (
    MarketPrice,
    StockSplit,
    WorkspaceMarketPriceOverride,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace
from finanzr.domain.net_worth import current_total, monthly_history
from finanzr.domain.real_estate import live_capital
from finanzr.domain.traded_history import monthly_traded_values


class _HistoryTransaction(NamedTuple):
    account_id: UUID
    instrument_id: UUID
    trade_date: date
    settlement_date: date | None
    operation_type: str
    cash_flow_type: str
    quantity: Decimal
    net_amount: Decimal
    base_net_amount: Decimal | None
    currency: str
    unit_price: Decimal | None
    is_saveback: bool


def _market_close_in_base(
    price: MarketPrice | WorkspaceMarketPriceOverride,
    current_workspace: Workspace,
    conversion_cache: dict[tuple[str, str, date], Decimal],
) -> Decimal | None:
    """Convert a stored market close without fabricating a missing FX history."""

    try:
        quote_currency = normalize_currency(price.currency)
        base_currency = normalize_currency(current_workspace.base_currency)
    except CurrencyConversionError:
        return None
    if quote_currency == base_currency:
        return price.close
    cache_key = (str(current_workspace.pk), quote_currency, price.quoted_at.date())
    if cache_key not in conversion_cache:
        try:
            conversion_cache[cache_key] = rate_to_base(
                quote_currency,
                base_currency,
                price.quoted_at.date(),
                workspace=current_workspace,
            ).rate
        except CurrencyConversionError:
            return None
    return price.close * conversion_cache[cache_key]


def _monthly_market_closes(
    current_workspace: Workspace, identity_by_instrument: dict[UUID, str]
) -> dict[str, dict[str, tuple[date, Decimal]]]:
    instrument_ids = list(identity_by_instrument)
    prices: list[MarketPrice] = list(
        MarketPrice.objects.filter(
            instrument_id__in=instrument_ids,
            granularity=MarketPrice.Granularity.SPOT,
        ).order_by("instrument_id", "quoted_at", "created_at")
    )
    overrides: list[WorkspaceMarketPriceOverride] = list(
        visible_market_rows_for_workspace(current_workspace, WorkspaceMarketPriceOverride)
        .filter(instrument_id__in=instrument_ids)
        .order_by("instrument_id", "quoted_at")
    )
    conversion_cache: dict[tuple[str, str, date], Decimal] = {}
    # Resolve read-only market scope once per instrument for this read so
    # historical quotes and overrides reuse the same validated workspace
    # without keeping scope state beyond this call.
    market_scope_by_instrument: dict[UUID, Workspace] = {}
    prices_by_month: dict[str, dict[str, tuple[date, Decimal]]] = {}

    all_prices: Iterable[MarketPrice | WorkspaceMarketPriceOverride] = chain(prices, overrides)
    for price in all_prices:
        instrument_id = price.instrument_id
        if instrument_id not in market_scope_by_instrument:
            market_scope_by_instrument[instrument_id] = market_scope_for_workspace(
                current_workspace, instrument_id
            )
        close_value = _market_close_in_base(
            price, market_scope_by_instrument[instrument_id], conversion_cache
        )
        key = identity_by_instrument.get(instrument_id, "")
        if not key or close_value is None:
            continue
        quoted_date = price.quoted_at.date()
        by_instrument = prices_by_month.setdefault(quoted_date.isoformat()[:7], {})
        previous = by_instrument.get(key)
        if previous is None or quoted_date >= previous[0]:
            by_instrument[key] = (quoted_date, close_value)
    return prices_by_month


def _valued_history_transactions(
    current_workspace: Workspace, kind: str, accounts: QuerySet[Account]
) -> list[tuple[_HistoryTransaction, float]]:
    queryset = Transaction.objects.filter(account__in=accounts, instrument__kind=kind)
    # Retain Transaction.Meta.ordering for same-day trades.
    transactions = cast(
        list[_HistoryTransaction],
        list(queryset.values_list(*_HistoryTransaction._fields, named=True)),
    )
    workspaces_by_account: dict[UUID, Workspace] | None = None
    transaction_conversion_cache: dict[tuple[UUID, str, str, date], Decimal | None] = {}
    valued_transactions: list[tuple[_HistoryTransaction, float]] = []
    invalid_instruments: set[UUID] = set()
    for item in transactions:
        amount: float | None = (
            number(item.base_net_amount) if item.base_net_amount is not None else None
        )
        if amount is None:
            try:
                quote_currency = normalize_currency(item.currency)
                base_currency = normalize_currency(current_workspace.base_currency)
                if quote_currency == base_currency:
                    amount = number(item.net_amount)
                else:
                    if workspaces_by_account is None:
                        account_ids = {row.account_id for row in transactions}
                        workspaces_by_account = {
                            account.pk: account.workspace
                            for account in accounts.filter(pk__in=account_ids).select_related(
                                "workspace"
                            )
                        }
                    owner = workspaces_by_account.get(item.account_id)
                    if owner is None:
                        invalid_instruments.add(item.instrument_id)
                        continue
                    cache_key = (
                        owner.pk,
                        quote_currency,
                        base_currency,
                        item.trade_date,
                    )
                    if cache_key not in transaction_conversion_cache:
                        try:
                            transaction_conversion_cache[cache_key] = rate_to_base(
                                quote_currency,
                                base_currency,
                                item.trade_date,
                                persist=False,
                                workspace=owner,
                            ).rate
                        except CurrencyConversionError:
                            transaction_conversion_cache[cache_key] = None
                    rate = transaction_conversion_cache[cache_key]
                    amount = None if rate is None else number(item.net_amount * rate)
            except CurrencyConversionError:
                amount = None
        if amount is None:
            invalid_instruments.add(item.instrument_id)
        else:
            valued_transactions.append((item, amount))

    # An unresolved FX leg invalidates the whole instrument history. Keeping
    # earlier buys while dropping an unconverted sell would overstate holdings.
    return [
        (item, amount)
        for item, amount in valued_transactions
        if item.instrument_id not in invalid_instruments
    ]


def _history_rows_and_contributions(
    kind: str,
    valid_transactions: list[tuple[_HistoryTransaction, float]],
    identity_by_instrument: dict[UUID, str],
) -> tuple[list[dict[str, Any]], dict[str, float], set[str]]:
    months: set[str] = set()
    transaction_rows: list[dict[str, Any]] = []
    contributions_by_month: dict[str, float] = defaultdict(float)
    for item, amount in valid_transactions:
        effective_date = (
            item.settlement_date
            if kind == "fund" and item.settlement_date is not None
            else item.trade_date
        )
        item_month = effective_date.isoformat()[:7]
        months.add(item_month)
        transaction_rows.append(
            history_calculation_row(
                kind=kind,
                identity=identity_by_instrument.get(item.instrument_id, ""),
                trade_date=item.trade_date,
                settlement_date=item.settlement_date,
                operation_type=item.operation_type,
                quantity=item.quantity,
                net_amount=item.net_amount,
                base_amount=amount,
                unit_price=item.unit_price,
            )
        )
        # Overview uses the stored flag to exclude contributions, including imported rows.
        if item.is_saveback:
            continue
        if item.cash_flow_type == Transaction.CashFlowType.CONTRIBUTION:
            contributions_by_month[item_month] += amount
        elif item.cash_flow_type == Transaction.CashFlowType.WITHDRAWAL:
            contributions_by_month[item_month] -= amount
        elif item.operation_type == Transaction.OperationType.BUY:
            contributions_by_month[item_month] += amount
        elif item.operation_type == Transaction.OperationType.SELL:
            contributions_by_month[item_month] -= amount
    return transaction_rows, contributions_by_month, months


def _traded_source_history(current_workspace: Workspace, kind: str) -> list[dict[str, Any]]:
    """Value traded positions at stored monthly closes when available.

    Market sources do not have synthetic history: months come from
    transactions and stored market closes. Valid closes are carried forward;
    an open position without a usable close is conservatively valued at its
    open base cost rather than being converted to zero.
    """

    instruments = list(workspace_instruments_for_workspace(current_workspace, kind))
    if not instruments:
        return []
    instrument_ids = [item.id for item in instruments]
    identity_scheme = calculation_identifier_scheme(kind)
    identity_by_instrument = {item.id: identifier(item, identity_scheme) for item in instruments}
    prices_by_month = _monthly_market_closes(current_workspace, identity_by_instrument)
    valid_transactions = _valued_history_transactions(
        current_workspace, kind, visible_accounts_for_workspace(current_workspace)
    )
    valid_identity_keys = {
        identity_by_instrument[item.instrument_id]
        for item, _amount in valid_transactions
        if identity_by_instrument.get(item.instrument_id)
    }
    monthly_prices = {
        month: {key: value for key, (_date, value) in values.items() if key in valid_identity_keys}
        for month, values in prices_by_month.items()
    }
    monthly_prices = {month: values for month, values in monthly_prices.items() if values}
    transaction_rows, contributions_by_month, transaction_months = _history_rows_and_contributions(
        kind, valid_transactions, identity_by_instrument
    )
    ordered_months = sorted(transaction_months.union(monthly_prices))
    if not ordered_months:
        return []

    fund_map: dict[str, dict[str, Any]] = {}
    if kind == "fund":
        for instrument in instruments:
            instrument_row = instrument_calculation_row(instrument)
            fund_map[instrument_row["isin"]] = instrument_row
    split_rows: list[StockSplitCalculationRow] = (
        stock_split_calculation_rows(
            visible_market_rows_for_workspace(current_workspace, StockSplit)
            .filter(instrument_id__in=instrument_ids)
            .select_related("instrument")
            .prefetch_related("instrument__identifiers")
        )
        if kind == "stock"
        else []
    )
    monthly_values = monthly_traded_values(
        kind=kind,
        ordered_months=ordered_months,
        transaction_rows=transaction_rows,
        prices_by_month=monthly_prices,
        fund_map=fund_map,
        split_rows=split_rows,
    )
    return [
        {
            "fecha": month,
            "cuenta_id": f"summary:{kind}",
            "valor": value,
            "aporte": contributions_by_month.get(month, 0.0),
        }
        for month, value in zip(ordered_months, monthly_values, strict=True)
    ]


def _summary_snapshot_row(snapshot: AccountSnapshot) -> dict[str, Any]:
    """Keep summary's internal calculation keys independent of legacy IDs."""

    value_key = "saldo" if snapshot.account.kind == Account.Kind.SAVINGS else "valor"
    return {
        "fecha": snapshot.date.isoformat(),
        "cuenta_id": str(snapshot.account_id),
        value_key: number(
            snapshot.base_value if snapshot.base_value is not None else snapshot.value
        ),
        "aporte": number(
            snapshot.base_contribution
            if snapshot.base_contribution is not None
            else snapshot.contribution
        ),
        "intereses": number(
            snapshot.base_earnings if snapshot.base_earnings is not None else snapshot.earnings
        ),
    }


def _overview_calculation(request: Request) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return overview_calculation(workspace(request), cast(User, request.user))


def overview_calculation(
    current_workspace: Workspace, user: User
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    included_sources, source_scope = effective_summary_sources(user, current_workspace)
    properties = real_estate_records_for_workspace(current_workspace)
    manual_assets = summary_manual_assets_for_workspace(current_workspace)
    all_savings = [
        _summary_snapshot_row(x)
        for x in AccountSnapshot.objects.select_related("account").filter(
            account__in=visible_accounts_for_workspace(current_workspace),
            account__kind=Account.Kind.SAVINGS,
        )
    ]
    all_investments = [
        _summary_snapshot_row(x)
        for x in AccountSnapshot.objects.select_related("account").filter(
            account__in=visible_accounts_for_workspace(current_workspace),
            account__kind=Account.Kind.MANUAL_INVESTMENT,
        )
    ]
    savings = all_savings if "savings" in included_sources else []
    investments = all_investments if "manual_investments" in included_sources else []
    selected_properties = properties if "crowdfunding" in included_sources else []
    source_series: dict[str, list[dict[str, Any]]] = {}
    for source_key, kind in (("funds", "fund"), ("stocks", "stock"), ("crypto", "crypto")):
        if source_key in included_sources:
            source_series[source_key] = _traded_source_history(current_workspace, kind)
    if "manual_assets" in included_sources:
        source_series["manual_assets"] = [
            {
                "fecha": item.valued_at.isoformat(),
                "cuenta_id": f"manual:{item.pk}",
                "valor": number(item.value),
                "aporte": 0,
            }
            for item in manual_assets
        ]
    history = monthly_history(
        savings,
        investments,
        selected_properties,
        source_series=source_series,
    )
    totals: dict[str, float] = {
        "savings": current_total(savings, "saldo"),
        "manual_investments": current_total(investments, "valor"),
        "crowdfunding": sum((live_capital(item) for item in selected_properties), 0.0),
        "funds": number(source_series.get("funds", [])[-1].get("valor"))
        if source_series.get("funds")
        else 0.0,
        "stocks": number(source_series.get("stocks", [])[-1].get("valor"))
        if source_series.get("stocks")
        else 0.0,
        "crypto": number(source_series.get("crypto", [])[-1].get("valor"))
        if source_series.get("crypto")
        else 0.0,
        "manual_assets": sum((number(item.value) for item in manual_assets), 0.0)
        if "manual_assets" in included_sources
        else 0.0,
    }
    totals = {key: (value if key in included_sources else 0.0) for key, value in totals.items()}
    latest_change = (
        float(history[-1]["total"]) - float(history[-2]["total"]) if len(history) > 1 else 0
    )
    total_interest = sum(number(item.get("intereses")) for item in savings + investments)
    breakdown = [
        {"key": key, "value": round(totals.get(key, 0.0), 2), "included": key in included_sources}
        for key in SUMMARY_SOURCE_KEYS
    ]
    summary_payload = {
        "total_savings": round(totals["savings"], 2),
        "total_investments": round(totals["manual_investments"], 2),
        "total_real_estate": round(totals["crowdfunding"], 2),
        "net_worth": round(sum(totals.values()), 2),
        "net_worth_change": round(latest_change, 2),
        "total_interest": round(total_interest, 2),
        "summary_sources": included_sources,
        "summary_sources_scope": source_scope,
        "source_breakdown": breakdown,
    }
    return summary_payload, history
