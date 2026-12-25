from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Account
from apps.api.instrument_queries import (
    workspace_instrument_for_workspace,
    workspace_instruments_for_workspace,
)
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    stock_split_calculation_rows,
)
from apps.api.market_queries import yahoo_ticker
from apps.api.sharing import (
    market_scope_for_workspace,
    visible_accounts_for_workspace,
    visible_market_rows_for_workspace,
)
from apps.api.transaction_queries import transaction_calculation_rows_for_workspace
from apps.market_data.fx import (
    CurrencyConversionError,
    FxConversion,
    normalize_currency,
    rates_to_base,
)
from apps.market_data.history import get_batch_instrument_charts
from apps.market_data.models import Instrument, InstrumentIdentifier, StockSplit
from apps.market_data.yahoo import MarketDataError
from apps.market_data.yahoo import chart as yahoo_chart
from apps.workspaces.models import Workspace
from finanzr.domain.investment_performance import (
    active_performance_assets,
    calculate_investment_performance,
)

PERFORMANCE_KINDS = {
    "fund": (Instrument.Kind.FUND, InstrumentIdentifier.Scheme.ISIN),
    "stock": (Instrument.Kind.STOCK, InstrumentIdentifier.Scheme.ISIN),
    "crypto": (Instrument.Kind.CRYPTO, InstrumentIdentifier.Scheme.CRYPTO_SYMBOL),
}


@dataclass(frozen=True, slots=True)
class PerformancePeriod:
    range_name: str = "1y"
    start_date: date | None = None
    end_date: date | None = None

    @property
    def start(self) -> str | None:
        return self.start_date.isoformat() if self.start_date is not None else None

    @property
    def end(self) -> str | None:
        return self.end_date.isoformat() if self.end_date is not None else None


@dataclass(frozen=True, slots=True)
class PerformanceDependencies:
    transaction_calculation_rows: Callable[
        [Workspace, str, Account | None], list[dict[str, Any]]
    ] = field(default=transaction_calculation_rows_for_workspace)
    workspace_instrument: Callable[[Workspace, str, str], Instrument] = field(
        default=workspace_instrument_for_workspace
    )
    yahoo_ticker: Callable[[Instrument], str] = field(default=yahoo_ticker)
    yahoo_chart: Callable[..., tuple[dict[str, Any], list[dict[str, Any]]]] = field(
        default=yahoo_chart
    )
    rates_to_base: Callable[..., dict[date, FxConversion]] = field(default=rates_to_base)
    calculate_investment_performance: Callable[..., list[dict[str, Any]]] = field(
        default=calculate_investment_performance
    )


_DEFAULT_PERIOD = PerformancePeriod()
_DEFAULT_DEPENDENCIES = PerformanceDependencies()


def _named_performance_bounds(range_name: str) -> tuple[date, date]:
    """Resolve preset ranges to stable inclusive calendar boundaries."""
    end = timezone.localdate()
    months = {"6m": 6, "1y": 12, "2y": 24}[range_name]
    month_index = end.year * 12 + end.month - 1 - months
    year, month = divmod(month_index, 12)
    start = end.replace(
        year=year,
        month=month + 1,
        day=min(end.day, monthrange(year, month + 1)[1]),
    )
    return start, end


def _resolve_instruments(
    current_workspace: Workspace,
    instrument_kind: str,
    identifier_scheme: str,
    assets: list[str],
    dependencies: PerformanceDependencies,
) -> dict[str, Instrument]:
    """Load visible instruments in one batch when using the default DB resolver."""
    if not assets:
        return {}
    if dependencies.workspace_instrument is workspace_instrument_for_workspace:
        visible = (
            workspace_instruments_for_workspace(current_workspace, instrument_kind)
            .filter(
                identifiers__scheme=identifier_scheme,
                identifiers__venue="",
                identifiers__value__in=assets,
            )
            .distinct()
        )
        asset_set = set(assets)
        resolved: dict[str, Instrument] = {}
        for instrument in visible:
            for identifier in instrument.identifiers.all():
                if (
                    identifier.scheme == identifier_scheme
                    and identifier.venue == ""
                    and identifier.value in asset_set
                ):
                    resolved[identifier.value] = instrument
        return resolved

    resolved_fallback: dict[str, Instrument] = {}
    for asset in assets:
        try:
            instrument = dependencies.workspace_instrument(
                current_workspace, identifier_scheme, asset
            )
        except (Http404, MarketDataError):
            continue
        if getattr(instrument, "kind", instrument_kind) != instrument_kind:
            continue
        resolved_fallback[asset] = instrument
    return resolved_fallback


def _performance_histories(
    current_workspace: Workspace,
    kind: str,
    rows: list[dict[str, Any]],
    period: PerformancePeriod,
    base_currency: str,
    dependencies: PerformanceDependencies,
    *,
    preferred_assets: set[str] | None = None,
) -> dict[str, dict[str, float]]:
    instrument_kind, identifier_scheme = PERFORMANCE_KINDS[kind]
    range_name, start, end = period.range_name, period.start, period.end
    start_date, end_date = period.start_date, period.end_date
    asset_key = "symbol" if kind == "crypto" else "isin"
    all_assets = sorted({str(row.get(asset_key, "")) for row in rows if row.get(asset_key)})
    assets = (
        sorted(asset for asset in all_assets if asset in preferred_assets)
        if preferred_assets
        else all_assets
    )
    interval = "1wk" if range_name == "2y" else "1d"
    if start_date and end_date and (end_date - start_date).days > 540:
        interval = "1wk"

    def _fetch_histories_for(candidate_assets: list[str]) -> dict[str, dict[str, float]]:
        resolved_instruments = _resolve_instruments(
            current_workspace, instrument_kind, identifier_scheme, candidate_assets, dependencies
        )
        has_foreign_accounts: bool | None = None
        chart_requests: dict[str, tuple[Instrument | None, str]] = {}
        source_workspaces: dict[str, Workspace] = {}
        for asset in candidate_assets:
            instrument = resolved_instruments.get(asset)
            if instrument is None:
                continue
            try:
                ticker = dependencies.yahoo_ticker(instrument)
            except MarketDataError:
                continue
            inst_pk = getattr(instrument, "pk", None)
            if inst_pk is None:
                source_workspaces[asset] = current_workspace
            else:
                if has_foreign_accounts is None:
                    has_foreign_accounts = (
                        visible_accounts_for_workspace(current_workspace)
                        .exclude(workspace=current_workspace)
                        .exists()
                    )
                source_workspaces[asset] = (
                    market_scope_for_workspace(current_workspace, inst_pk)
                    if has_foreign_accounts
                    else current_workspace
                )
            chart_requests[asset] = (instrument, ticker)

        if not chart_requests:
            return {}

        raw_charts = get_batch_instrument_charts(
            chart_requests,
            range_name=range_name if range_name != "custom" else "1y",
            interval=interval,
            start=start,
            end=end,
            fetch_chart=dependencies.yahoo_chart,
        )

        parsed_by_asset: dict[str, tuple[str, list[tuple[date, float]]]] = {}
        dates_by_fx_group: dict[tuple[str, UUID], set[date]] = {}
        assets_by_fx_group: dict[tuple[str, UUID], list[str]] = {}
        workspace_by_id: dict[UUID, Workspace] = {}

        for asset in chart_requests:
            chart_result = raw_charts.get(asset)
            if chart_result is None:
                continue
            meta, points = chart_result
            try:
                currency = normalize_currency(meta.get("currency") or "EUR")
            except CurrencyConversionError:
                continue
            dated_prices: list[tuple[date, float]] = []
            for point in points:
                raw_fecha = point.get("fecha")
                raw_price = point.get("precio", point.get("close"))
                if not raw_fecha or raw_price in (None, ""):
                    continue
                try:
                    point_date = date.fromisoformat(str(raw_fecha)[:10])
                    price_float = float(str(raw_price))
                except ValueError:
                    continue
                if start_date and end_date and not (start_date <= point_date <= end_date):
                    continue
                dated_prices.append((point_date, price_float))
            if not dated_prices:
                continue
            parsed_by_asset[asset] = (currency, dated_prices)
            scope_ws = source_workspaces[asset]
            workspace_by_id[scope_ws.pk] = scope_ws
            fx_group = (currency, scope_ws.pk)
            assets_by_fx_group.setdefault(fx_group, []).append(asset)
            dates_by_fx_group.setdefault(fx_group, set()).update(
                point_date for point_date, _price in dated_prices
            )

        conversions_by_asset: dict[str, dict[date, FxConversion]] = {}
        for fx_group, date_set in dates_by_fx_group.items():
            currency, scope_ws_id = fx_group
            scope_ws = workspace_by_id[scope_ws_id]
            group_assets = assets_by_fx_group[fx_group]
            try:
                shared_conversions = dependencies.rates_to_base(
                    currency,
                    base_currency,
                    sorted(date_set),
                    workspace=scope_ws,
                )
                for asset in group_assets:
                    conversions_by_asset[asset] = shared_conversions
            except CurrencyConversionError:
                # Preserve per-asset fault isolation if one asset contains an unconvertible date.
                if len(group_assets) == 1:
                    conversions_by_asset[group_assets[0]] = {}
                    continue
                for asset in group_assets:
                    _asset_currency, asset_dates = parsed_by_asset[asset]
                    try:
                        conversions_by_asset[asset] = dependencies.rates_to_base(
                            currency,
                            base_currency,
                            sorted({point_date for point_date, _price in asset_dates}),
                            workspace=scope_ws,
                        )
                    except CurrencyConversionError:
                        conversions_by_asset[asset] = {}

        result_histories: dict[str, dict[str, float]] = {}
        for asset in chart_requests:
            parsed = parsed_by_asset.get(asset)
            if parsed is None:
                result_histories[asset] = {}
                continue
            _currency, dated_prices = parsed
            conversions = conversions_by_asset.get(asset, {})
            if not conversions:
                result_histories[asset] = {}
                continue
            converted: dict[str, float] = {}
            for point_date, price_float in dated_prices:
                conversion = conversions.get(point_date)
                if conversion is None:
                    continue
                converted[point_date.isoformat()] = round(price_float * float(conversion.rate), 8)
            result_histories[asset] = converted
        return result_histories

    histories = _fetch_histories_for(assets)
    if preferred_assets and len(assets) < len(all_assets) and not any(histories.values()):
        # Fall back to remaining closed assets if active assets lack tickers or fail to load.
        asset_set = set(assets)
        remaining = [asset for asset in all_assets if asset not in asset_set]
        histories.update(_fetch_histories_for(remaining))
    return histories


def investment_performance_report(
    current_workspace: Workspace,
    kind: str,
    selected_account: Account | None = None,
    *,
    period: PerformancePeriod = _DEFAULT_PERIOD,
    ignore_savebacks: bool = False,
    dependencies: PerformanceDependencies = _DEFAULT_DEPENDENCIES,
) -> dict[str, Any]:
    """Build historical performance for a workspace-scoped investment kind."""
    instrument_kind, _ = PERFORMANCE_KINDS[kind]
    account_value = str(selected_account.id) if selected_account is not None else "all"
    base_currency = normalize_currency(current_workspace.base_currency)
    start, end = period.start, period.end
    if period.start_date and period.end_date:
        timeline_start, timeline_end = start, end
    else:
        named_start, named_end = _named_performance_bounds(period.range_name)
        timeline_start, timeline_end = named_start.isoformat(), named_end.isoformat()
    rows = dependencies.transaction_calculation_rows(
        current_workspace, instrument_kind, selected_account
    )
    result: dict[str, Any] = {
        "range": f"{start}_{end}" if start and end else period.range_name,
        "account_id": account_value,
        "base_currency": base_currency,
        "data": [],
    }
    if not rows:
        return result

    split_rows: list[StockSplitCalculationRow] | tuple[()] = (
        [
            row
            for row in stock_split_calculation_rows(
                visible_market_rows_for_workspace(current_workspace, StockSplit)
                .select_related("instrument")
                .prefetch_related("instrument__identifiers")
            )
            if row["isin"]
        ]
        if kind == "stock"
        else ()
    )
    active_assets = active_performance_assets(
        rows,
        kind=kind,
        account_id=account_value,
        splits=split_rows,
        timeline_start=timeline_start,
        timeline_end=timeline_end,
    )
    histories = _performance_histories(
        current_workspace,
        kind,
        rows,
        period,
        base_currency,
        dependencies,
        preferred_assets=active_assets or None,
    )
    result["data"] = [
        {
            "date": point["fecha"],
            "value": point["valor"],
            "invested": point["invertido"],
            "pnl": point["pnl"],
            "pnl_percent": point["pnl_pct"],
        }
        for point in dependencies.calculate_investment_performance(
            rows,
            histories,
            kind=kind,
            account_id=account_value,
            splits=split_rows,
            ignore_savebacks=kind == "stock" and ignore_savebacks,
            timeline_start=timeline_start,
            timeline_end=timeline_end,
        )
    ]
    return result
