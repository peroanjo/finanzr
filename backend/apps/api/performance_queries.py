from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from math import isfinite
from typing import Any
from uuid import UUID

from django.db.models import QuerySet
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
    market_scopes_for_workspace,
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
from apps.market_data.models import Instrument, InstrumentIdentifier, MarketPrice, StockSplit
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
    instruments: dict[str, Instrument] | None = None,
    accounts: QuerySet[Account] | None = None,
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

    window_start: date | None = start_date
    if window_start is None and range_name in {"6m", "1y", "2y"}:
        window_start, _ = _named_performance_bounds(range_name)

    earliest_tx_by_asset: dict[str, date] = {}
    for row in rows:
        asset_id = str(row.get(asset_key, "")).strip()
        raw_tx_date = row.get("fecha_operacion")
        if not asset_id or not raw_tx_date:
            continue
        try:
            tx_date = date.fromisoformat(str(raw_tx_date)[:10])
        except ValueError:
            continue
        prev_tx = earliest_tx_by_asset.get(asset_id)
        if prev_tx is None or tx_date < prev_tx:
            earliest_tx_by_asset[asset_id] = tx_date

    def _prior_boundary_closes(
        missing_assets: list[str],
        resolved_instruments: dict[str, Instrument],
        chart_requests: dict[str, tuple[Instrument | None, str]],
    ) -> dict[str, tuple[date, float, str]]:
        """Resolve the latest real market close before ``window_start``.

        When a range starts on a market holiday for one exchange (for example
        Boxing Day in Europe while US markets trade), assets held prior to
        ``window_start`` would otherwise lack a quote on day one and jump into
        the series on the next trading day. Carrying forward their last real
        close before ``window_start`` prevents that artificial step without
        emitting chart points earlier than ``window_start``.
        """
        if window_start is None or not missing_assets:
            return {}
        lookback_days = 21 if interval == "1wk" else 14
        lookback_start = window_start - timedelta(days=lookback_days)
        preferred_granularity = (
            MarketPrice.Granularity.WEEK if interval == "1wk" else MarketPrice.Granularity.DAY
        )
        prior_by_asset: dict[str, tuple[date, float, str]] = {}

        assets_by_inst_id: dict[UUID, list[str]] = {}
        for asset in missing_assets:
            instrument = resolved_instruments.get(asset)
            inst_pk = getattr(instrument, "pk", None)
            if inst_pk is not None:
                assets_by_inst_id.setdefault(inst_pk, []).append(asset)

        if assets_by_inst_id:
            start_dt = datetime(
                lookback_start.year, lookback_start.month, lookback_start.day, tzinfo=UTC
            )
            end_dt = datetime(window_start.year, window_start.month, window_start.day, tzinfo=UTC)
            db_rows = (
                MarketPrice.objects.filter(
                    instrument_id__in=assets_by_inst_id.keys(),
                    granularity__in=(
                        MarketPrice.Granularity.DAY,
                        MarketPrice.Granularity.WEEK,
                    ),
                    quoted_at__gte=start_dt,
                    quoted_at__lt=end_dt,
                )
                .order_by("instrument_id", "-quoted_at", "-created_at")
                .values_list("instrument_id", "quoted_at", "close", "currency", "granularity")
            )
            best_by_inst: dict[UUID, tuple[date, int, float, str]] = {}
            for inst_id, quoted_at, close_val, raw_currency, granularity in db_rows:
                point_date = quoted_at.date()
                if not (lookback_start <= point_date < window_start):
                    continue
                price_float = float(close_val)
                if not isfinite(price_float) or price_float < 0:
                    continue
                try:
                    point_currency = normalize_currency(raw_currency or "EUR")
                except CurrencyConversionError:
                    continue
                priority = 1 if granularity == preferred_granularity else 0
                current = best_by_inst.get(inst_id)
                if current is None or (point_date, priority) > (current[0], current[1]):
                    best_by_inst[inst_id] = (point_date, priority, price_float, point_currency)
            for inst_id, (
                point_date,
                _priority,
                price_float,
                point_currency,
            ) in best_by_inst.items():
                for asset in assets_by_inst_id.get(inst_id, ()):
                    prior_by_asset[asset] = (point_date, price_float, point_currency)

        still_missing = [asset for asset in missing_assets if asset not in prior_by_asset]
        if still_missing and dependencies.yahoo_chart is yahoo_chart:
            fallback_requests = {
                asset: chart_requests[asset] for asset in still_missing if asset in chart_requests
            }
            if fallback_requests:
                lookback_end = window_start - timedelta(days=1)
                fallback_charts = get_batch_instrument_charts(
                    fallback_requests,
                    range_name="1m",
                    interval=interval,
                    start=lookback_start.isoformat(),
                    end=lookback_end.isoformat(),
                    fetch_chart=dependencies.yahoo_chart,
                )
                for asset, chart_result in fallback_charts.items():
                    if chart_result is None:
                        continue
                    meta, points = chart_result
                    try:
                        point_currency = normalize_currency(meta.get("currency") or "EUR")
                    except CurrencyConversionError:
                        continue
                    best_point: tuple[date, float] | None = None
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
                        if not isfinite(price_float) or price_float < 0:
                            continue
                        if not (lookback_start <= point_date < window_start):
                            continue
                        if best_point is None or point_date > best_point[0]:
                            best_point = (point_date, price_float)
                    if best_point is not None:
                        prior_by_asset[asset] = (best_point[0], best_point[1], point_currency)

        return prior_by_asset

    def _fetch_histories_for(candidate_assets: list[str]) -> dict[str, dict[str, float]]:
        resolved_instruments = (
            instruments
            if instruments is not None
            else _resolve_instruments(
                current_workspace,
                instrument_kind,
                identifier_scheme,
                candidate_assets,
                dependencies,
            )
        )
        chart_requests: dict[str, tuple[Instrument | None, str]] = {}
        instrument_ids: dict[str, UUID] = {}
        for asset in candidate_assets:
            instrument = resolved_instruments.get(asset)
            if instrument is None:
                continue
            try:
                ticker = dependencies.yahoo_ticker(instrument)
            except MarketDataError:
                continue
            inst_pk = getattr(instrument, "pk", None)
            if inst_pk is not None:
                instrument_ids[asset] = inst_pk
            chart_requests[asset] = (instrument, ticker)

        if not chart_requests:
            return {}

        scopes = {}
        if instrument_ids and (
            accounts is not None
            or visible_accounts_for_workspace(current_workspace)
            .exclude(workspace=current_workspace)
            .exists()
        ):
            scopes = market_scopes_for_workspace(
                current_workspace, instrument_ids.values(), accounts=accounts
            )
        source_workspaces = {
            asset: scopes.get(pk, current_workspace) for asset, pk in instrument_ids.items()
        }

        raw_charts = get_batch_instrument_charts(
            chart_requests,
            range_name=range_name if range_name != "custom" else "1y",
            interval=interval,
            start=start,
            end=end,
            fetch_chart=dependencies.yahoo_chart,
        )

        parsed_by_asset: dict[str, list[tuple[date, float, str]]] = {}
        dates_by_fx_group: dict[tuple[str, UUID], set[date]] = {}
        assets_by_fx_group: dict[tuple[str, UUID], set[str]] = {}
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
            dated_prices: list[tuple[date, float, str]] = []
            latest_prior_in_response: tuple[date, float, str] | None = None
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
                if not isfinite(price_float) or price_float < 0:
                    continue
                if start_date and end_date:
                    if point_date > end_date:
                        continue
                    if point_date < start_date:
                        if (
                            latest_prior_in_response is None
                            or point_date > latest_prior_in_response[0]
                        ):
                            latest_prior_in_response = (point_date, price_float, currency)
                        continue
                dated_prices.append((point_date, price_float, currency))
            if not dated_prices:
                continue
            if (
                latest_prior_in_response is not None
                and window_start is not None
                and min(item[0] for item in dated_prices) > window_start
                and earliest_tx_by_asset.get(asset) is not None
                and earliest_tx_by_asset[asset] <= window_start
            ):
                dated_prices.insert(0, latest_prior_in_response)
            parsed_by_asset[asset] = dated_prices

        if window_start is not None:
            missing_prior = [
                asset
                for asset, dated_prices in parsed_by_asset.items()
                if min(item[0] for item in dated_prices) > window_start
                and earliest_tx_by_asset.get(asset) is not None
                and earliest_tx_by_asset[asset] <= window_start
            ]
            if missing_prior:
                prior_closes = _prior_boundary_closes(
                    missing_prior, resolved_instruments, chart_requests
                )
                for asset, prior_point in prior_closes.items():
                    parsed_by_asset[asset].insert(0, prior_point)

        for asset, dated_prices in parsed_by_asset.items():
            scope_ws = source_workspaces.get(asset, current_workspace)
            workspace_by_id[scope_ws.pk] = scope_ws
            for point_date, _price, point_currency in dated_prices:
                fx_group = (point_currency, scope_ws.pk)
                assets_by_fx_group.setdefault(fx_group, set()).add(asset)
                dates_by_fx_group.setdefault(fx_group, set()).add(point_date)

        conversions_by_asset: dict[str, dict[tuple[str, date], FxConversion]] = {}
        for fx_group, date_set in dates_by_fx_group.items():
            currency, scope_ws_id = fx_group
            scope_ws = workspace_by_id[scope_ws_id]
            group_assets = sorted(assets_by_fx_group[fx_group])
            try:
                shared_conversions = dependencies.rates_to_base(
                    currency,
                    base_currency,
                    sorted(date_set),
                    workspace=scope_ws,
                )
                for asset in group_assets:
                    asset_map = conversions_by_asset.setdefault(asset, {})
                    for point_date, conv in shared_conversions.items():
                        asset_map[(currency, point_date)] = conv
            except CurrencyConversionError:
                # Preserve per-asset fault isolation if one asset contains an unconvertible date.
                for asset in group_assets:
                    asset_dates = sorted(
                        {
                            point_date
                            for point_date, _price, point_currency in parsed_by_asset[asset]
                            if point_currency == currency
                        }
                    )
                    if not asset_dates:
                        continue
                    try:
                        asset_conversions = dependencies.rates_to_base(
                            currency,
                            base_currency,
                            asset_dates,
                            workspace=scope_ws,
                        )
                    except CurrencyConversionError:
                        # Retry without an optional pre-boundary anchor date so one stale
                        # holiday FX gap never drops an entire valid performance series.
                        in_window_dates = (
                            [d for d in asset_dates if d >= window_start]
                            if window_start is not None
                            else []
                        )
                        if not in_window_dates or len(in_window_dates) == len(asset_dates):
                            continue
                        try:
                            asset_conversions = dependencies.rates_to_base(
                                currency,
                                base_currency,
                                in_window_dates,
                                workspace=scope_ws,
                            )
                        except CurrencyConversionError:
                            continue
                    asset_map = conversions_by_asset.setdefault(asset, {})
                    for point_date, conv in asset_conversions.items():
                        asset_map[(currency, point_date)] = conv

        result_histories: dict[str, dict[str, float]] = {}
        for asset in chart_requests:
            asset_prices = parsed_by_asset.get(asset)
            if not asset_prices:
                result_histories[asset] = {}
                continue
            conversions = conversions_by_asset.get(asset, {})
            if not conversions:
                result_histories[asset] = {}
                continue
            converted: dict[str, float] = {}
            for point_date, price_float, point_currency in asset_prices:
                conversion = conversions.get((point_currency, point_date))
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
        performance_point(point)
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


def performance_point(point: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": point["fecha"],
        "value": point["valor"],
        "invested": point["invertido"],
        "pnl": point["pnl"],
        "pnl_percent": point["pnl_pct"],
    }
