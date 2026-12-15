from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
from typing import Any

from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Account
from apps.api.instrument_queries import workspace_instrument_for_workspace
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    stock_split_calculation_rows,
)
from apps.api.market_queries import yahoo_ticker
from apps.api.sharing import market_scope_for_workspace, visible_market_rows_for_workspace
from apps.api.transaction_queries import transaction_calculation_rows_for_workspace
from apps.market_data.fx import (
    CurrencyConversionError,
    FxConversion,
    normalize_currency,
    rates_to_base,
)
from apps.market_data.models import Instrument, InstrumentIdentifier, StockSplit
from apps.market_data.yahoo import MarketDataError
from apps.market_data.yahoo import chart as yahoo_chart
from apps.workspaces.models import Workspace
from finanzr.domain.investment_performance import calculate_investment_performance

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
    ] = transaction_calculation_rows_for_workspace
    workspace_instrument: Callable[[Workspace, str, str], Instrument] = (
        workspace_instrument_for_workspace
    )
    yahoo_ticker: Callable[[Instrument], str] = yahoo_ticker
    yahoo_chart: Callable[..., tuple[dict[str, Any], list[dict[str, Any]]]] = yahoo_chart
    rates_to_base: Callable[..., dict[date, FxConversion]] = rates_to_base
    calculate_investment_performance: Callable[..., list[dict[str, Any]]] = (
        calculate_investment_performance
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


def _performance_histories(
    current_workspace: Workspace,
    kind: str,
    rows: list[dict[str, Any]],
    period: PerformancePeriod,
    base_currency: str,
    dependencies: PerformanceDependencies,
) -> dict[str, dict[str, float]]:
    instrument_kind, identifier_scheme = PERFORMANCE_KINDS[kind]
    range_name, start, end = period.range_name, period.start, period.end
    start_date, end_date = period.start_date, period.end_date
    asset_key = "symbol" if kind == "crypto" else "isin"
    assets = sorted({str(row.get(asset_key, "")) for row in rows if row.get(asset_key)})
    tickers: dict[str, str] = {}
    source_workspaces: dict[str, Workspace] = {}
    for asset in assets:
        try:
            instrument = dependencies.workspace_instrument(
                current_workspace, identifier_scheme, asset
            )
            if getattr(instrument, "kind", instrument_kind) != instrument_kind:
                continue
            tickers[asset] = dependencies.yahoo_ticker(instrument)
            source_workspaces[asset] = market_scope_for_workspace(
                current_workspace, getattr(instrument, "pk", None)
            )
        except (Http404, MarketDataError):
            # Missing identifiers/tickers are isolated to that instrument.
            continue

    interval = "1wk" if range_name == "2y" else "1d"
    if start_date and end_date and (end_date - start_date).days > 540:
        interval = "1wk"

    def load_history(asset: str, ticker: str) -> tuple[str, dict[str, float]]:
        try:
            meta, points = dependencies.yahoo_chart(
                ticker,
                range_name=range_name if range_name != "custom" else "1y",
                interval=interval,
                start=start,
                end=end,
            )
            currency = normalize_currency(meta.get("currency") or "EUR")
            dated_points = [
                (date.fromisoformat(str(point["fecha"])), point)
                for point in points
                if point.get("fecha") and point.get("precio", point.get("close")) not in (None, "")
            ]
            if start_date and end_date:
                dated_points = [
                    (point_date, point)
                    for point_date, point in dated_points
                    if start_date <= point_date <= end_date
                ]
            if not dated_points:
                return asset, {}
            conversions = dependencies.rates_to_base(
                currency,
                base_currency,
                [point_date for point_date, _point in dated_points],
                workspace=source_workspaces[asset],
            )
            converted: dict[str, float] = {}
            for point_date, point in dated_points:
                raw_price = point.get("precio", point.get("close"))
                conversion = conversions.get(point_date)
                if conversion is None or raw_price in (None, ""):
                    continue
                converted[point_date.isoformat()] = round(
                    float(str(raw_price)) * float(conversion.rate), 8
                )
            return asset, converted
        except (MarketDataError, CurrencyConversionError, ValueError, KeyError):
            return asset, {}

    histories: dict[str, dict[str, float]] = {}
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(tickers)))) as executor:
        futures = {
            executor.submit(load_history, asset, ticker): asset for asset, ticker in tickers.items()
        }
        for future in as_completed(futures):
            asset, history = future.result()
            histories[asset] = history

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

    histories = _performance_histories(
        current_workspace, kind, rows, period, base_currency, dependencies
    )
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
