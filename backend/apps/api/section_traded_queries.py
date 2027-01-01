"""Section-scoped visibility and valuation of mixed traded assets."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.api.analysis_queries import _analyzed_positions, _section_analysis_market_data
from apps.api.market_data_projection import instrument_row, stock_split_calculation_rows
from apps.api.performance_queries import (
    PerformancePeriod,
    _named_performance_bounds,
    _performance_histories,
    performance_point,
)
from apps.api.performance_views import _performance_period, performance_dependencies
from apps.api.position_projection import native_position_rows
from apps.api.projection import identifier
from apps.api.report_fx import ReportFx
from apps.api.section_queries import traded_calculator_kind
from apps.api.sharing import (
    market_scopes_for_workspace,
    scoped_market_rows,
    visible_section_accounts,
)
from apps.api.transaction_projection import (
    CalculationTransaction,
    calculation_identifier_scheme,
    calculation_row,
)
from apps.market_data.fx import normalize_currency
from apps.market_data.models import Instrument, InstrumentIdentifier, StockSplit
from apps.transactions.models import Transaction
from apps.workspaces.models import WorkspaceSection
from finanzr.domain.funds import calculate_fund_realized_pnl
from finanzr.domain.investment_performance import (
    PerformanceValuation,
    active_performance_assets,
    investment_performance_valuations,
)
from finanzr.domain.stocks import calculate_stock_positions


def traded_accounts(section: WorkspaceSection) -> QuerySet[Account]:
    return visible_section_accounts(section.workspace, section).filter(
        tracking_mode=Account.TrackingMode.TRADED, archived_at__isnull=True
    )


def selected_account(request: Request, section: WorkspaceSection) -> Account | None:
    value = request.query_params.get("account_id")
    if not value or value == "all":
        return None
    try:
        account_id = UUID(value)
    except ValueError as exc:
        raise ValidationError({"error": _("A valid account ID was expected")}) from exc
    return get_object_or_404(traded_accounts(section), pk=account_id)


def section_instruments(
    section: WorkspaceSection, *, allowed_only: bool = True
) -> QuerySet[Instrument]:
    # The catalog is workspace-wide. Shared holdings expose only the instruments
    # actually held in accounts placed in this section.
    instruments = (
        Instrument.objects.filter(
            Q(workspace_links__workspace=section.workspace)
            | Q(transactions__account__in=traded_accounts(section))
        )
        .prefetch_related("identifiers")
        .order_by("name", "pk")
        .distinct()
    )
    if allowed_only:
        instruments = instruments.filter(kind__in=section.config["allowed_instrument_kinds"])
    return instruments


def section_transactions(
    section: WorkspaceSection, account: Account | None = None
) -> QuerySet[Transaction]:
    accounts = traded_accounts(section)
    if account is not None:
        accounts = accounts.filter(pk=account.pk)
    return (
        Transaction.objects.filter(
            account__in=accounts, instrument__kind__in=section.config["allowed_instrument_kinds"]
        )
        .select_related("account__provider", "instrument")
        .prefetch_related("instrument__identifiers")
        .order_by("trade_date", "created_at", "pk")
    )


def instrument_identity(instrument: Instrument) -> str:
    return identifier(instrument, calculation_identifier_scheme(instrument.kind))


def _calculation_groups(
    section: WorkspaceSection, account: Account | None
) -> tuple[dict[str, list[dict[str, Any]]], dict[UUID, Instrument]]:
    accounts = traded_accounts(section)
    if account is not None:
        accounts = accounts.filter(pk=account.pk)
    projected = [
        CalculationTransaction(*values)
        for values in Transaction.objects.filter(
            account__in=accounts,
            instrument__kind__in=section.config["allowed_instrument_kinds"],
        )
        .order_by("trade_date", "created_at", "pk")
        .values_list(*CalculationTransaction._fields)
    ]
    if not projected:
        return defaultdict(list), {}
    instruments = {
        item.pk: item
        for item in Instrument.objects.filter(
            pk__in={row.instrument_id for row in projected}
        ).prefetch_related("identifiers")
    }
    identities = {pk: instrument_identity(item) for pk, item in instruments.items()}
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in projected:
        instrument = instruments.get(item.instrument_id)
        if instrument is None:
            continue
        row = calculation_row(
            item,
            kind=instrument.kind,
            identity=identities[item.instrument_id],
            instrument_name=instrument.name,
            account_name=item.account__name,
            platform=(
                item.account__provider__name
                if item.account__provider__name is not None
                else item.account__provider_label
            ),
        )
        if item.base_net_amount is not None:
            row["importe_base"] = item.base_net_amount
        if instrument.kind == Instrument.Kind.CRYPTO:
            row["titulos"] = item.quantity
        rows[instrument.kind].append(row)
    return rows, instruments


def ignore_savebacks(request: Request, section: WorkspaceSection) -> bool:
    raw = request.query_params.get("ignore_savebacks")
    if raw is not None and raw != "":
        return raw.casefold() in {"1", "true"}
    return bool(section.config.get("enable_savebacks") and section.config.get("exclude_savebacks"))


def _position_rows(
    calculated: list[dict[str, Any]],
    instruments: dict[UUID, Instrument],
    kind: str,
    base_currency: str,
    fund_realized: dict[str, Decimal],
) -> list[dict[str, Any]]:
    result = []
    by_id = {str(pk): instrument for pk, instrument in instruments.items()}
    for row in native_position_rows(
        calculated, instruments.values(), kind=kind, base_currency=base_currency
    ):
        instrument = by_id[row["instrument_id"]]
        identity = instrument_identity(instrument)
        metadata = instrument_row(instrument)
        cost, quantity, pnl = row["cost"], row["quantity"], row["unrealized_pnl"]
        row.pop("kind")
        result.append(
            {
                **row,
                "instrument_kind": kind,
                "identifier": identity,
                "ticker": identifier(instrument, InstrumentIdentifier.Scheme.YAHOO),
                "quote_currency": metadata["quote_currency"],
                "asset_class": metadata["asset_class"],
                "subtype": metadata["subtype"],
                "average_price": row.get("average_price", cost / quantity if quantity else None),
                "return_percent": row.get(
                    "return_percent", pnl / cost if pnl is not None and cost else None
                ),
                "realized_pnl": float(fund_realized.get(identity, Decimal(0)))
                if kind == Instrument.Kind.FUND
                else row["realized_pnl"],
            }
        )
    return result


def section_analysis(request: Request, section: WorkspaceSection) -> dict[str, Any]:
    account = selected_account(request, section)
    workspace = section.workspace
    base_currency = normalize_currency(workspace.base_currency)
    accounts = traded_accounts(section)
    if account is not None:
        accounts = accounts.filter(pk=account.pk)
    rows, instruments = _calculation_groups(section, account)
    market = _section_analysis_market_data(
        workspace, instruments, accounts, ReportFx(persist=True), skip_missing_fx=False
    )
    kinds = section.config["allowed_instrument_kinds"]
    equities = {Instrument.Kind.STOCK, Instrument.Kind.ETF}
    equity_kinds = {
        instrument_identity(item): item.kind
        for item in instruments.values()
        if item.kind in equities
    }
    grouped_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for kind, group in rows.items():
        grouped_rows[traded_calculator_kind(kind)].extend(group)
    calculated_by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for kind, group in grouped_rows.items():
        calculated = _analyzed_positions(
            kind,
            group,
            market[kind],
            account=account,
            ignore_savebacks=ignore_savebacks(request, section),
            stock_calculator=calculate_stock_positions,
            include_exact_quantity=True,
        )
        for position in calculated:
            actual_kind = equity_kinds[position["isin"]] if kind == Instrument.Kind.STOCK else kind
            calculated_by_kind[actual_kind].append(position)

    realized = {}
    positions = []
    for kind in kinds:
        group = rows.get(kind, [])
        calculated = calculated_by_kind[kind]
        fund_realized: dict[str, Decimal] = {}
        if kind == Instrument.Kind.FUND:
            by_identity: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for trade in group:
                by_identity[trade["isin"]].append(trade)
            fund_realized = {
                identity: calculate_fund_realized_pnl(trades)
                for identity, trades in by_identity.items()
            }
        rows_for_kind = _position_rows(calculated, instruments, kind, base_currency, fund_realized)
        positions.extend(rows_for_kind)
        realized[kind] = (
            sum(fund_realized.values(), Decimal(0))
            if kind == Instrument.Kind.FUND
            else sum((Decimal(str(row["realized_pnl"])) for row in rows_for_kind), Decimal(0))
        )
    return {
        "positions": positions,
        "realized_pnl": float(sum(realized.values())),
        "realized_pnl_by_kind": {kind: float(value) for kind, value in realized.items()},
        "base_currency": base_currency,
        "allowed_instrument_kinds": kinds,
    }


def _performance_bounds(
    period: PerformancePeriod, rows: dict[str, list[dict[str, Any]]]
) -> tuple[PerformancePeriod, str, str]:
    if period.start and period.end:
        return period, period.start, period.end
    if period.range_name != "all":
        start, end = _named_performance_bounds(period.range_name)
        return period, start.isoformat(), end.isoformat()
    end = timezone.localdate()
    start = min(
        (date.fromisoformat(row["fecha_operacion"]) for group in rows.values() for row in group),
        default=end,
    )
    start = min(start, end)
    return PerformancePeriod("all", start, end), start.isoformat(), end.isoformat()


def _combined_performance(
    series: list[list[PerformanceValuation]],
) -> list[dict[str, Any]]:
    combined: dict[str, PerformanceValuation] = {}
    for valuations in series:
        for point in valuations:
            current = combined.get(point.date)
            if current is None:
                combined[point.date] = point
            else:
                combined[point.date] = PerformanceValuation(
                    point.date,
                    current.value + point.value,
                    current.net_invested + point.net_invested,
                    current.pnl + point.pnl,
                    current.contributions + point.contributions,
                )
    return [performance_point(combined[day].as_point()) for day in sorted(combined)]


def section_performance(request: Request, section: WorkspaceSection) -> Response:
    requested_period = _performance_period(request, allow_all=True)
    if isinstance(requested_period, Response):
        return requested_period
    account = selected_account(request, section)
    accounts = traded_accounts(section)
    if account is not None:
        accounts = accounts.filter(pk=account.pk)
    workspace = section.workspace
    account_value = str(account.pk) if account else "all"
    base_currency = normalize_currency(workspace.base_currency)
    rows, instruments = _calculation_groups(section, account)
    period, start, end = _performance_bounds(requested_period, rows)
    # Funds and stocks share the ISIN namespace. Keep their histories separate
    # so each group's operation labels and capital flow rules stay intact.
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for kind, group in rows.items():
        groups[traded_calculator_kind(kind)].extend(group)
    stock_ids = [
        pk
        for pk, instrument in instruments.items()
        if traded_calculator_kind(instrument.kind) == "stock"
    ]
    scopes = market_scopes_for_workspace(workspace, stock_ids, accounts=accounts)
    splits = stock_split_calculation_rows(
        scoped_market_rows(StockSplit, scopes)
        .select_related("instrument")
        .prefetch_related("instrument__identifiers")
    )
    histories: dict[str, dict[str, dict[str, float]]] = {}
    dependencies = performance_dependencies()
    for kind, group in groups.items():
        asset_key = "symbol" if kind == "crypto" else "isin"
        unconverted = {
            row[asset_key]
            for row in group
            if row["fecha_operacion"] <= end and row["importe_base"] is None
        }
        if unconverted:
            # A missing transaction conversion makes capital flows for this asset incomplete.
            groups[kind] = group = [row for row in group if row[asset_key] not in unconverted]
        kind_splits = splits if kind == "stock" else []
        active = active_performance_assets(
            group,
            kind=kind,
            account_id=account_value,
            splits=kind_splits,
            timeline_start=start,
            timeline_end=end,
        )
        histories[kind] = _performance_histories(
            workspace,
            kind,
            group,
            period,
            base_currency,
            dependencies,
            preferred_assets=active or None,
            instruments={
                instrument_identity(item): item
                for item in instruments.values()
                if traded_calculator_kind(item.kind) == kind
            },
            accounts=accounts,
        )
    # Evaluate each kind on the same calendar. A carried quote still reflects
    # trades and splits effective on dates when only another market traded.
    valuation_dates = {
        row["fecha_operacion"]
        for kind, group in groups.items()
        for row in group
        if histories[kind].get(row["symbol" if kind == "crypto" else "isin"])
    }
    valuation_dates.update(
        day
        for histories_by_asset in histories.values()
        for prices in histories_by_asset.values()
        for day in prices
    )
    series = [
        investment_performance_valuations(
            group,
            histories[kind],
            kind=kind,
            account_id=account_value,
            splits=splits if kind == "stock" else (),
            ignore_savebacks=ignore_savebacks(request, section),
            timeline_start=start,
            timeline_end=end,
            valuation_dates=valuation_dates,
        )
        for kind, group in groups.items()
    ]
    return Response(
        {
            "range": f"{requested_period.start}_{requested_period.end}"
            if requested_period.start
            else period.range_name,
            "account_id": account_value,
            "base_currency": base_currency,
            "data": _combined_performance(series),
        }
    )
