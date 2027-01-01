from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal
from itertools import chain
from typing import Any, NamedTuple, cast
from uuid import UUID

from django.db.models import QuerySet
from rest_framework.request import Request

from apps.accounts.models import Account, AccountSnapshot
from apps.api.context import workspace
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    stock_split_calculation_rows,
)
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.projection import identifier, number
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.api.report_fx import ReportFx
from apps.api.section_projection import section_breakdown_row, section_preference_fields
from apps.api.section_queries import (
    active_report_sections,
    section_accounts,
    section_projects,
    snapshot_base_amounts,
    traded_calculator_kind,
)
from apps.api.sharing import (
    market_scopes_for_workspace,
    scoped_market_rows,
    unplaced_resources,
    visible_accounts_for_workspace,
)
from apps.api.transaction_projection import (
    calculation_identifier_scheme,
    history_calculation_row,
)
from apps.common.section_preferences import effective_overview_sections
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
    Instrument,
    MarketPrice,
    StockSplit,
    WorkspaceMarketPriceOverride,
)
from apps.portfolio.models import ManualAsset
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceSection
from apps.workspaces.section_templates import CLASSIC_SECTIONS, PatrimonyBucket, SectionEngine
from finanzr.domain.net_worth import current_total, monthly_history
from finanzr.domain.real_estate import live_capital
from finanzr.domain.traded_history import monthly_traded_values

_TRADED_SOURCES = {"fund": "funds", "stock": "stocks", "crypto": "crypto"}
_MonthlyCloses = dict[str, dict[str, tuple[date, Decimal]]]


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


def _monthly_market_closes(
    identity_by_instrument: dict[UUID, str],
    scopes: dict[UUID, Workspace],
    fx: ReportFx,
) -> _MonthlyCloses:
    prices = MarketPrice.objects.filter(
        instrument_id__in=identity_by_instrument, granularity=MarketPrice.Granularity.SPOT
    ).order_by("instrument_id", "quoted_at", "created_at")
    overrides = scoped_market_rows(WorkspaceMarketPriceOverride, scopes).order_by(
        "instrument_id", "quoted_at"
    )
    prices_by_month: _MonthlyCloses = {}

    all_prices: Iterable[MarketPrice | WorkspaceMarketPriceOverride] = chain(prices, overrides)
    for price in all_prices:
        key = identity_by_instrument[price.instrument_id]
        if not key:
            continue
        quoted_date = price.quoted_at.date()
        try:
            rate = fx.conversion(scopes[price.instrument_id], price.currency, quoted_date).rate
        except CurrencyConversionError:
            continue
        by_instrument = prices_by_month.setdefault(quoted_date.isoformat()[:7], {})
        previous = by_instrument.get(key)
        if previous is None or quoted_date >= previous[0]:
            by_instrument[key] = (quoted_date, price.close * rate)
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

    def owners() -> dict[UUID, Workspace]:
        return {
            account.pk: account.workspace
            for account in accounts.filter(
                pk__in={item.account_id for item in transactions}
            ).select_related("workspace")
        }

    return _complete_instrument_histories(_history_amounts(current_workspace, transactions, owners))


def _history_amounts(
    current_workspace: Workspace,
    transactions: list[_HistoryTransaction],
    account_owners: Callable[[], dict[UUID, Workspace]],
) -> list[tuple[_HistoryTransaction, float | None]]:
    workspaces_by_account: dict[UUID, Workspace] | None = None
    transaction_conversion_cache: dict[tuple[UUID, str, str, date], Decimal | None] = {}
    valued_transactions: list[tuple[_HistoryTransaction, float | None]] = []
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
                        workspaces_by_account = account_owners()
                    owner = workspaces_by_account.get(item.account_id)
                    if owner is None:
                        valued_transactions.append((item, None))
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
        valued_transactions.append((item, amount))
    return valued_transactions


def _complete_instrument_histories(
    valued_transactions: list[tuple[_HistoryTransaction, float | None]],
) -> list[tuple[_HistoryTransaction, float]]:
    # Dropping an unconverted sell while keeping buys would overstate holdings.
    invalid = {item.instrument_id for item, amount in valued_transactions if amount is None}
    return [
        (item, amount)
        for item, amount in valued_transactions
        if amount is not None and item.instrument_id not in invalid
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


def _traded_source_history(
    current_workspace: Workspace, kind: str, accounts: QuerySet[Account], fx: ReportFx
) -> list[dict[str, Any]]:
    """Value traded positions at stored monthly closes when available.

    Market sources do not have synthetic history: months come from
    transactions and stored market closes. Valid closes are carried forward;
    an open position without a usable close is conservatively valued at its
    open base cost rather than being converted to zero.
    """

    instruments = list(
        Instrument.objects.filter(kind=kind, transactions__account__in=accounts)
        .distinct()
        .prefetch_related("identifiers")
    )
    if not instruments:
        return []
    instrument_ids = [item.id for item in instruments]
    identity_scheme = calculation_identifier_scheme(kind)
    identity_by_instrument = {item.id: identifier(item, identity_scheme) for item in instruments}
    scopes = market_scopes_for_workspace(current_workspace, instrument_ids, accounts=accounts)
    prices_by_month = _monthly_market_closes(identity_by_instrument, scopes, fx)
    valid_transactions = _valued_history_transactions(current_workspace, kind, accounts)
    split_rows = (
        stock_split_calculation_rows(
            scoped_market_rows(StockSplit, scopes)
            .select_related("instrument")
            .prefetch_related("instrument__identifiers")
        )
        if kind == "stock"
        else []
    )
    return _traded_history(
        kind, identity_by_instrument, prices_by_month, valid_transactions, split_rows
    )


def _traded_history(
    kind: str,
    identity_by_instrument: dict[UUID, str],
    prices_by_month: _MonthlyCloses,
    valid_transactions: list[tuple[_HistoryTransaction, float]],
    split_rows: list[StockSplitCalculationRow],
    *,
    section_id: UUID | None = None,
) -> list[dict[str, Any]]:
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

    monthly_values = monthly_traded_values(
        kind=kind,
        ordered_months=ordered_months,
        transaction_rows=transaction_rows,
        prices_by_month=monthly_prices,
        split_rows=split_rows,
    )
    return [
        {
            "fecha": month,
            "cuenta_id": str(section_id) if section_id is not None else f"summary:{kind}",
            "valor": value,
            "aporte": contributions_by_month.get(month, 0.0),
        }
        for month, value in zip(ordered_months, monthly_values, strict=True)
    ]


def _summary_snapshot_row(
    snapshot: AccountSnapshot, fx: ReportFx, *, liquid: bool
) -> dict[str, Any] | None:
    amounts = snapshot_base_amounts(snapshot, fx)
    if amounts.value is None:
        return None
    return {
        "fecha": snapshot.date.isoformat(),
        "cuenta_id": str(snapshot.account_id),
        "saldo" if liquid else "valor": float(amounts.value),
        "aporte": number(amounts.contribution),
        "intereses": number(amounts.earnings),
    }


def _overview_calculation(request: Request) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return overview_calculation(workspace(request), cast(User, request.user))


def overview_calculation(
    current_workspace: Workspace, user: User, *, fx: ReportFx | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    sections = active_report_sections(current_workspace)
    if sections is not None:
        return _section_overview(current_workspace, user, sections, fx=fx)
    return _legacy_overview(current_workspace, user, fx=fx)


def _legacy_overview(
    current_workspace: Workspace, user: User, *, fx: ReportFx | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    included_sources, source_scope = effective_summary_sources(user, current_workspace)
    properties = real_estate_records_for_workspace(current_workspace)
    manual_assets = summary_manual_assets_for_workspace(current_workspace)
    accounts = visible_accounts_for_workspace(current_workspace)
    market_fx = fx if fx is not None else ReportFx(persist=True)
    fx = fx if fx is not None else ReportFx()
    savings: list[dict[str, Any]] = []
    investments: list[dict[str, Any]] = []
    selected_balance_kinds = {
        kind
        for kind in (Account.Kind.SAVINGS, Account.Kind.MANUAL_INVESTMENT)
        if CLASSIC_SECTIONS[kind].summary_source in included_sources
    }
    for snapshot in AccountSnapshot.objects.select_related("account__workspace").filter(
        account__in=accounts.filter(kind__in=selected_balance_kinds)
    ):
        liquid = snapshot.account.kind == Account.Kind.SAVINGS
        row = _summary_snapshot_row(snapshot, fx, liquid=liquid)
        if row is not None:
            (savings if liquid else investments).append(row)
    selected_properties = properties if "crowdfunding" in included_sources else []
    source_series: dict[str, list[dict[str, Any]]] = {}
    active_accounts = accounts.filter(archived_at__isnull=True)
    for kind, source_key in _TRADED_SOURCES.items():
        if source_key in included_sources:
            source_series[source_key] = _traded_source_history(
                current_workspace, kind, active_accounts, market_fx
            )
    if "manual_assets" in included_sources:
        source_series["manual_assets"] = _manual_history(manual_assets)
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
    return _summary_payload(
        totals, included_sources, source_scope, history, savings + investments
    ), history


def _summary_payload(
    totals: dict[str, float],
    included_sources: list[str],
    source_scope: str,
    history: list[dict[str, Any]],
    balance_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    latest_change = (
        float(history[-1]["total"]) - float(history[-2]["total"]) if len(history) > 1 else 0
    )
    total_interest = sum(number(item.get("intereses")) for item in balance_rows)
    breakdown = [
        {"key": key, "value": round(totals.get(key, 0.0), 2), "included": key in included_sources}
        for key in SUMMARY_SOURCE_KEYS
    ]
    return {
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


def _manual_history(assets: list[ManualAsset]) -> list[dict[str, Any]]:
    return [
        {
            "fecha": item.valued_at.isoformat(),
            "cuenta_id": f"manual:{item.pk}",
            "valor": number(item.value),
            "aporte": 0,
        }
        for item in assets
    ]


def _last_history_value(rows: list[dict[str, Any]]) -> float:
    return number(rows[-1]["valor"]) if rows else 0.0


def _section_traded_history(
    workspace: Workspace,
    sections: list[WorkspaceSection],
    legacy_sources: list[str],
    fx: ReportFx,
) -> tuple[dict[str, list[dict[str, Any]]], dict[UUID, float], set[str]]:
    traded = [section for section in sections if section.engine == SectionEngine.TRADED_PORTFOLIO]
    eligible = section_accounts(
        workspace,
        traded,
        unplaced=unplaced_resources(workspace, Account).filter(
            tracking_mode=Account.TrackingMode.TRADED,
            kind__in=[
                kind
                for kind, slot in CLASSIC_SECTIONS.items()
                if slot.summary_source in legacy_sources
            ],
        ),
    )
    accounts = {account.pk: account for account in eligible}
    transactions = cast(
        list[_HistoryTransaction],
        list(
            Transaction.objects.filter(account_id__in=accounts).values_list(
                *_HistoryTransaction._fields, named=True
            )
        ),
    )
    instruments = {
        item.pk: item
        for item in Instrument.objects.filter(
            pk__in={row.instrument_id for row in transactions}
        ).prefetch_related("identifiers")
    }
    series: dict[str, list[dict[str, Any]]] = {}
    values: dict[UUID, float] = defaultdict(float)
    included_sources = {
        _TRADED_SOURCES[traded_calculator_kind(kind)]
        for section in traded
        for kind in section.config["allowed_instrument_kinds"]
    }
    if not instruments:
        return series, values, included_sources

    # Load and convert each trade and each price once, regardless of section and instrument kind.
    scopes = market_scopes_for_workspace(workspace, instruments, accounts=eligible)
    raw_closes = _monthly_market_closes({pk: str(pk) for pk in instruments}, scopes, fx)
    identities = {
        pk: identifier(item, calculation_identifier_scheme(item.kind))
        for pk, item in instruments.items()
    }
    kinds_by_instrument = {
        pk: traded_calculator_kind(item.kind) for pk, item in instruments.items()
    }
    equity_scopes = {
        pk: scope for pk, scope in scopes.items() if kinds_by_instrument[pk] == "stock"
    }
    splits = stock_split_calculation_rows(
        scoped_market_rows(StockSplit, equity_scopes)
        .select_related("instrument")
        .prefetch_related("instrument__identifiers")
    )
    closes_by_kind: dict[str, _MonthlyCloses] = defaultdict(dict)
    for month, closes in raw_closes.items():
        for key, close in closes.items():
            pk = UUID(key)
            closes_by_kind[kinds_by_instrument[pk]].setdefault(month, {})[identities[pk]] = close

    section_groups: dict[
        tuple[UUID | None, str], list[tuple[_HistoryTransaction, float | None]]
    ] = defaultdict(list)
    for item, amount in _history_amounts(
        workspace,
        transactions,
        lambda: {pk: account.workspace for pk, account in accounts.items()},
    ):
        kind = kinds_by_instrument[item.instrument_id]
        section_id = accounts[item.account_id].visible_section_id
        section_groups[section_id, kind].append((item, amount))

    for (section_id, kind), rows in section_groups.items():
        history = _traded_history(
            kind,
            identities,
            closes_by_kind[kind],
            _complete_instrument_histories(rows),
            splits if kind == "stock" else [],
            section_id=section_id,
        )
        if section_id is not None:
            values[section_id] += _last_history_value(history)
        source = _TRADED_SOURCES[kind]
        included_sources.add(source)
        series.setdefault(source, []).extend(history)
    return series, values, included_sources


def _section_overview(
    workspace: Workspace,
    user: User,
    sections: list[WorkspaceSection],
    *,
    fx: ReportFx | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    preference = effective_overview_sections(user, workspace)
    selected = set(preference.included_section_ids)
    sections_by_id = {section.pk: section for section in sections}
    balances = [section for section in sections if section.engine == SectionEngine.BALANCE_ACCOUNTS]
    legacy_sources, _scope = effective_summary_sources(user, workspace)
    accounts = section_accounts(
        workspace,
        balances,
        unplaced=unplaced_resources(workspace, Account).filter(
            kind__in=[
                kind
                for kind in (Account.Kind.SAVINGS, Account.Kind.MANUAL_INVESTMENT)
                if CLASSIC_SECTIONS[kind].summary_source in legacy_sources
            ]
        ),
    )
    account_placements = dict(accounts.values_list("pk", "visible_section_id"))
    snapshots_by_section: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    unplaced_savings: list[dict[str, Any]] = []
    unplaced_investments: list[dict[str, Any]] = []
    fx = fx if fx is not None else ReportFx()
    for snapshot in AccountSnapshot.objects.select_related("account__workspace").filter(
        account_id__in=account_placements
    ):
        section_id = account_placements[snapshot.account_id]
        liquid = (
            sections_by_id[section_id].patrimony_bucket == PatrimonyBucket.LIQUID
            if section_id is not None
            else snapshot.account.kind == Account.Kind.SAVINGS
        )
        row = _summary_snapshot_row(snapshot, fx, liquid=liquid)
        if row is None:
            continue
        if section_id is not None:
            snapshots_by_section[section_id].append(row)
        else:
            (unplaced_savings if liquid else unplaced_investments).append(row)

    selected_sections = [section for section in sections if section.pk in selected]
    series, values, included_sources = _section_traded_history(
        workspace, selected_sections, legacy_sources, fx
    )
    savings = list(unplaced_savings)
    investments = list(unplaced_investments)
    if savings:
        included_sources.add("savings")
    if investments:
        included_sources.add("manual_investments")
    for section in balances:
        liquid = section.patrimony_bucket == PatrimonyBucket.LIQUID
        snapshots = snapshots_by_section[section.pk]
        values[section.pk] = current_total(snapshots, "saldo" if liquid else "valor")
        if section.pk in selected:
            included_sources.add("savings" if liquid else "manual_investments")
            (savings if liquid else investments).extend(snapshots)

    projects = []
    for section_id, project in section_projects(
        workspace, sections, include_unplaced="crowdfunding" in legacy_sources
    ):
        if section_id is not None:
            values[section_id] += live_capital(project)
        if section_id is None or section_id in selected:
            included_sources.add("crowdfunding")
            projects.append(project)

    has_cashflow_sections = any(
        section.pk in selected and section.engine == SectionEngine.CASHFLOW_PROJECTS
        for section in sections
    )
    if has_cashflow_sections:
        included_sources.add("crowdfunding")
    manual_assets = summary_manual_assets_for_workspace(workspace)
    manual_value = sum((number(item.value) for item in manual_assets), 0.0)
    if preference.include_manual_assets:
        included_sources.add("manual_assets")
        series["manual_assets"] = _manual_history(manual_assets)

    history = monthly_history(savings, investments, projects, source_series=series)
    totals = {
        "savings": current_total(savings, "saldo"),
        "manual_investments": current_total(investments, "valor"),
        "crowdfunding": sum((live_capital(item) for item in projects), 0.0),
        **{key: current_total(series.get(key, []), "valor") for key in _TRADED_SOURCES.values()},
        "manual_assets": manual_value if preference.include_manual_assets else 0.0,
    }
    summary = _summary_payload(
        totals,
        [key for key in SUMMARY_SOURCE_KEYS if key in included_sources],
        "personal" if preference.source == "personal" else "installation",
        history,
        savings + investments,
    )
    liquid_value = current_total(unplaced_savings, "saldo") + sum(
        values[section.pk]
        for section in sections
        if section.pk in selected and section.patrimony_bucket == PatrimonyBucket.LIQUID
    )
    return {
        **summary,
        **section_preference_fields("overview", preference),
        "total_liquid": round(liquid_value, 2),
        "total_invested": round(sum(totals.values()) - liquid_value, 2),
        "has_cashflow_sections": has_cashflow_sections,
        "section_breakdown": [
            section_breakdown_row(section, values[section.pk], included=section.pk in selected)
            for section in sections
        ],
        "manual_assets_value": round(manual_value, 2),
    }, history
