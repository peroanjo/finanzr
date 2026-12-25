"""Persistent PostgreSQL and short-TTL intraday cache for market chart histories."""

from __future__ import annotations

import threading
import time
from calendar import monthrange
from collections import OrderedDict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from django.conf import settings
from django.utils import timezone

from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import Instrument, MarketPrice
from apps.market_data.yahoo import MarketDataError
from apps.market_data.yahoo import chart as default_yahoo_chart

ChartFetcher = Callable[..., tuple[dict[str, Any], list[dict[str, Any]]]]
ChartResponse = tuple[dict[str, Any], list[dict[str, Any]]]
_CachedMarketRow = tuple[
    datetime, Decimal | None, Decimal | None, Decimal | None, Decimal, str, datetime
]

PERSISTENT_INTERVAL_GRANULARITY: dict[str, str] = {
    "1d": MarketPrice.Granularity.DAY,
    "1wk": MarketPrice.Granularity.WEEK,
    "1mo": MarketPrice.Granularity.MONTH,
}
INTRADAY_INTERVALS = frozenset({"15m", "1h", "4h"})

_RANGE_MONTHS: dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "6m": 6,
    "1y": 12,
    "2y": 24,
}
_GRACE_DAYS: dict[str, int] = {
    "1d": 10,
    "1wk": 18,
    "1mo": 45,
}
_MAX_INTERIOR_GAP_DAYS: dict[str, int] = {
    "1d": 14,
    "1wk": 21,
    "1mo": 45,
}
_TOPUP_OVERLAP_DAYS: dict[str, int] = {
    "1d": 7,
    "1wk": 21,
    "1mo": 62,
}
_DEFAULT_DAILY_TTL_SECONDS = 900
_DEFAULT_INTRADAY_TTL_SECONDS = 120
_MAX_MEMORY_ENTRIES = 512
_MAX_DECIMAL_PRICE = Decimal("1e14")


@dataclass(frozen=True, slots=True)
class _CoverageInterval:
    start: date
    end: date
    fetched_on: date


@dataclass(frozen=True, slots=True)
class _CoverageEntry:
    intervals: tuple[_CoverageInterval, ...]
    fetched_at: float
    currency: str

    def covers_range(self, target_start: date, target_end: date) -> bool:
        return any(item.start <= target_start and item.end >= target_end for item in self.intervals)

    def covers_historical_range(self, target_start: date, target_end: date) -> bool:
        return any(
            item.start <= target_start and item.end >= target_end and item.fetched_on > target_end
            for item in self.intervals
        )

    def covers_start_through(self, target_start: date, covered_until: date) -> bool:
        return any(
            item.start <= target_start and item.end >= covered_until for item in self.intervals
        )


@dataclass(frozen=True, slots=True)
class _IntradayEntry:
    meta: dict[str, Any]
    points: list[dict[str, Any]]
    fetched_at: float


class _InFlight:
    __slots__ = ("event", "result", "error")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: ChartResponse | None = None
        self.error: BaseException | None = None


_CACHE_LOCK = threading.Lock()
_COVERAGE_CACHE: OrderedDict[tuple[UUID, str], _CoverageEntry] = OrderedDict()
_INTRADAY_CACHE: OrderedDict[
    tuple[UUID | None, str, str, str, str | None, str | None], _IntradayEntry
] = OrderedDict()
_INVALIDATED_AT: OrderedDict[UUID, datetime] = OrderedDict()

_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT: dict[tuple[Any, ...], _InFlight] = {}


def _daily_ttl_seconds() -> int:
    value = getattr(settings, "MARKET_CHART_CACHE_TTL_SECONDS", _DEFAULT_DAILY_TTL_SECONDS)
    return max(0, int(value))


def _intraday_ttl_seconds() -> int:
    value = getattr(settings, "MARKET_CHART_INTRADAY_TTL_SECONDS", _DEFAULT_INTRADAY_TTL_SECONDS)
    return max(0, int(value))


def _clone_chart_response(response: ChartResponse) -> ChartResponse:
    meta, points = response
    return dict(meta), [dict(point) for point in points]


def clear_memory_caches() -> None:
    """Clear in-process coverage and intraday caches (intended for tests)."""
    with _CACHE_LOCK:
        _COVERAGE_CACHE.clear()
        _INTRADAY_CACHE.clear()
        _INVALIDATED_AT.clear()


def invalidate_instrument_chart_freshness(instrument_ids: Iterable[UUID]) -> None:
    """Mark instruments as requiring a fresh trailing check on next chart read."""
    ids = list(instrument_ids)
    if not ids:
        return
    now = timezone.now()
    id_set = set(ids)
    with _CACHE_LOCK:
        for inst_id in id_set:
            _INVALIDATED_AT[inst_id] = now
            _INVALIDATED_AT.move_to_end(inst_id)
        while len(_INVALIDATED_AT) > _MAX_MEMORY_ENTRIES:
            _INVALIDATED_AT.popitem(last=False)
        for cov_key in [key for key in _COVERAGE_CACHE if key[0] in id_set]:
            _COVERAGE_CACHE.pop(cov_key, None)
        for intra_key in [key for key in _INTRADAY_CACHE if key[0] in id_set]:
            _INTRADAY_CACHE.pop(intra_key, None)


def invalidate_instrument_chart_cache(instrument_id: UUID) -> None:
    """Purge persisted Yahoo historical candles and memory entries for an instrument."""
    MarketPrice.objects.filter(
        instrument_id=instrument_id,
        source="yahoo",
        granularity__in=tuple(PERSISTENT_INTERVAL_GRANULARITY.values()),
    ).delete()
    invalidate_instrument_chart_freshness((instrument_id,))


def resolve_chart_bounds(
    range_name: str,
    start: str | None = None,
    end: str | None = None,
) -> tuple[date, date] | None:
    """Resolve a chart range or custom start/end pair into inclusive calendar dates."""
    if start and end:
        try:
            start_date = date.fromisoformat(start[:10])
            end_date = date.fromisoformat(end[:10])
        except ValueError:
            return None
        if start_date > end_date:
            return None
        return start_date, end_date
    months = _RANGE_MONTHS.get(range_name)
    if months is None:
        return None
    today = timezone.localdate()
    month_index = today.year * 12 + today.month - 1 - months
    year, month = divmod(month_index, 12)
    start_date = today.replace(
        year=year,
        month=month + 1,
        day=min(today.day, monthrange(year, month + 1)[1]),
    )
    return start_date, today


def _date_to_utc_datetime(value: date) -> datetime:
    return datetime(value.year, value.month, value.day, 0, 0, tzinfo=UTC)


def _to_decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite() or dec < 0 or dec >= _MAX_DECIMAL_PRICE:
        return None
    return dec


def _coalesced_fetch(
    fetch_chart: ChartFetcher,
    ticker: str,
    *,
    range_name: str,
    interval: str,
    start: str | None,
    end: str | None,
) -> ChartResponse:
    """Deduplicate identical concurrent outbound chart calls."""
    key = (id(fetch_chart), ticker, range_name, interval, start, end)
    with _INFLIGHT_LOCK:
        existing = _INFLIGHT.get(key)
        if existing is None:
            flight = _InFlight()
            _INFLIGHT[key] = flight
            leader = True
        else:
            flight = existing
            leader = False

    if not leader:
        flight.event.wait()
        if flight.error is not None:
            raise flight.error
        assert flight.result is not None
        return _clone_chart_response(flight.result)

    try:
        result = fetch_chart(
            ticker,
            range_name=range_name,
            interval=interval,
            start=start,
            end=end,
        )
        flight.result = result
        return _clone_chart_response(result)
    except BaseException as exc:
        flight.error = exc
        raise
    finally:
        flight.event.set()
        with _INFLIGHT_LOCK:
            if _INFLIGHT.get(key) is flight:
                _INFLIGHT.pop(key, None)


def _merge_coverage_intervals(
    existing: tuple[_CoverageInterval, ...],
    new_start: date,
    new_end: date,
    fetched_on: date,
) -> tuple[_CoverageInterval, ...]:
    ordered = sorted(
        (*existing, _CoverageInterval(new_start, new_end, fetched_on)),
        key=lambda item: (item.start, item.end),
    )
    merged: list[_CoverageInterval] = []
    for item in ordered:
        if not merged or item.start > merged[-1].end + timedelta(days=1):
            merged.append(item)
        else:
            prev = merged[-1]
            # Preserve the conservative fetch date when merging overlapping intervals so a
            # newer slice cannot falsely mark an older unrefreshed tail as fetched later.
            end_fetched_on = (
                item.fetched_on
                if item.end > prev.end
                else prev.fetched_on
                if prev.end > item.end
                else max(prev.fetched_on, item.fetched_on)
            )
            merged[-1] = _CoverageInterval(
                start=prev.start,
                end=max(prev.end, item.end),
                fetched_on=end_fetched_on,
            )
    return tuple(merged[-8:])


def _set_coverage(
    instrument_id: UUID,
    granularity: str,
    fetched_start: date,
    fetched_end: date,
    currency: str,
    today: date,
) -> None:
    clamped_end = min(fetched_end, today)
    if fetched_start > clamped_end:
        return
    key = (instrument_id, granularity)
    now_mono = time.monotonic()
    with _CACHE_LOCK:
        previous = _COVERAGE_CACHE.get(key)
        intervals = _merge_coverage_intervals(
            previous.intervals if previous is not None else (),
            fetched_start,
            clamped_end,
            today,
        )
        _COVERAGE_CACHE[key] = _CoverageEntry(
            intervals=intervals,
            fetched_at=now_mono,
            currency=currency,
        )
        _COVERAGE_CACHE.move_to_end(key)
        _INVALIDATED_AT.pop(instrument_id, None)
        while len(_COVERAGE_CACHE) > _MAX_MEMORY_ENTRIES:
            _COVERAGE_CACHE.popitem(last=False)


def _get_coverage(instrument_id: UUID, granularity: str) -> _CoverageEntry | None:
    with _CACHE_LOCK:
        entry = _COVERAGE_CACHE.get((instrument_id, granularity))
        if entry is not None:
            _COVERAGE_CACHE.move_to_end((instrument_id, granularity))
        return entry


def _get_invalidated_at(instrument_id: UUID) -> datetime | None:
    with _CACHE_LOCK:
        return _INVALIDATED_AT.get(instrument_id)


def _build_market_price_rows(
    instrument_id: UUID,
    granularity: str,
    meta: dict[str, Any],
    points: list[dict[str, Any]],
    now: datetime,
) -> list[MarketPrice]:
    try:
        currency = normalize_currency(meta.get("currency") or "EUR")
    except CurrencyConversionError:
        currency = "EUR"

    by_quoted_at: dict[datetime, MarketPrice] = {}
    for point in points:
        raw_date = point.get("fecha")
        if not raw_date:
            continue
        try:
            point_date = date.fromisoformat(str(raw_date)[:10])
        except ValueError:
            continue
        close = _to_decimal(point.get("close", point.get("precio")))
        if close is None:
            continue
        open_val = _to_decimal(point.get("open"))
        high_val = _to_decimal(point.get("high"))
        low_val = _to_decimal(point.get("low"))
        quoted_at = _date_to_utc_datetime(point_date)
        by_quoted_at[quoted_at] = MarketPrice(
            instrument_id=instrument_id,
            quoted_at=quoted_at,
            granularity=granularity,
            open=open_val if open_val is not None else close,
            high=high_val if high_val is not None else close,
            low=low_val if low_val is not None else close,
            close=close,
            currency=currency,
            source="yahoo",
            created_at=now,
            updated_at=now,
        )
    return list(by_quoted_at.values())


def _upsert_market_prices(rows: list[MarketPrice]) -> None:
    if not rows:
        return
    # Deduplicate and sort deterministically to prevent PostgreSQL CardinalityViolation
    # and multi-row ON CONFLICT lock-order deadlocks.
    unique_rows: dict[tuple[UUID, datetime, str, str], MarketPrice] = {}
    for row in rows:
        key = (row.instrument_id, row.quoted_at, row.granularity, row.source)
        unique_rows[key] = row
    ordered = sorted(
        unique_rows.values(),
        key=lambda row: (row.instrument_id, row.granularity, row.source, row.quoted_at),
    )
    MarketPrice.objects.bulk_create(
        ordered,
        update_conflicts=True,
        unique_fields=["instrument", "quoted_at", "granularity", "source"],
        update_fields=["open", "high", "low", "close", "currency", "updated_at"],
    )


def _db_row_to_point(
    quoted_at: datetime,
    open_val: Decimal | None,
    high_val: Decimal | None,
    low_val: Decimal | None,
    close_val: Decimal,
) -> dict[str, Any]:
    close_f = float(close_val)
    return {
        "fecha": quoted_at.date().isoformat(),
        "precio": close_f,
        "open": float(open_val) if open_val is not None else close_f,
        "high": float(high_val) if high_val is not None else close_f,
        "low": float(low_val) if low_val is not None else close_f,
        "close": close_f,
    }


def _has_interior_gap(dates: list[date], max_gap_days: int) -> bool:
    for previous, current in zip(dates, dates[1:], strict=False):
        if (current - previous).days > max_gap_days:
            return True
    return False


def _evaluate_cached_rows(
    instrument_id: UUID,
    interval: str,
    granularity: str,
    rows: list[_CachedMarketRow],
    target_start: date,
    target_end: date,
    today: date,
    now_dt: datetime,
    now_mono: float,
    ttl_seconds: int,
) -> tuple[str, date | None]:
    """Classify cached rows for an instrument as ``hit``, ``topup``, or ``miss``."""
    if not rows:
        return "miss", None

    grace = timedelta(days=_GRACE_DAYS[interval])
    max_gap = _MAX_INTERIOR_GAP_DAYS[interval]
    effective_end = min(target_end, today)
    row_dates = [row[0].date() for row in rows]
    in_range_dates = [d for d in row_dates if target_start <= d <= target_end]
    earliest_date = row_dates[0]
    latest_date = row_dates[-1]
    max_updated_at = max(row[6] for row in rows)
    coverage = _get_coverage(instrument_id, granularity)
    invalidated_at = _get_invalidated_at(instrument_id)

    contiguous_mem_coverage = coverage is not None and coverage.covers_range(
        target_start, effective_end
    )

    if not in_range_dates:
        # Only trust an empty in-range slice if in-process coverage proves we already
        # fetched the complete contiguous range after it completed.
        if (
            target_end < today
            and coverage is not None
            and coverage.covers_historical_range(target_start, target_end)
        ):
            return "hit", None
        return "miss", None

    if not contiguous_mem_coverage and _has_interior_gap(row_dates, max_gap):
        return "miss", None

    start_covered = earliest_date <= target_start + grace or (
        coverage is not None and coverage.covers_start_through(target_start, in_range_dates[-1])
    )
    if not start_covered:
        return "miss", None

    if target_end < today:
        latest_in_range = in_range_dates[-1]
        if latest_in_range >= target_end:
            return "hit", None
        fetched_after_end = timezone.localtime(max_updated_at).date() > target_end or (
            coverage is not None and coverage.covers_historical_range(target_start, target_end)
        )
        if fetched_after_end and (
            latest_in_range >= target_end - grace
            or (coverage is not None and coverage.covers_historical_range(target_start, target_end))
        ):
            return "hit", None
        topup_start = max(
            target_start,
            latest_in_range - timedelta(days=_TOPUP_OVERLAP_DAYS[interval]),
        )
        return "topup", topup_start

    was_invalidated = invalidated_at is not None and max_updated_at <= invalidated_at
    if not was_invalidated and ttl_seconds > 0:
        mem_fresh = (
            coverage is not None
            and coverage.covers_range(target_start, today)
            and (now_mono - coverage.fetched_at) < ttl_seconds
        )
        db_fresh = (
            latest_date >= today - grace and (now_dt - max_updated_at).total_seconds() < ttl_seconds
        )
        if mem_fresh or db_fresh:
            return "hit", None

    topup_start = max(target_start, latest_date - timedelta(days=_TOPUP_OVERLAP_DAYS[interval]))
    return "topup", topup_start


def _filter_rows_to_points(
    rows: list[_CachedMarketRow],
    target_start: date,
    target_end: date,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    points: list[dict[str, Any]] = []
    currency = "EUR"
    for quoted_at, open_val, high_val, low_val, close_val, row_currency, _updated_at in rows:
        row_date = quoted_at.date()
        currency = row_currency or currency
        if target_start <= row_date <= target_end:
            points.append(_db_row_to_point(quoted_at, open_val, high_val, low_val, close_val))
    return {"currency": currency}, points


def _merge_cached_and_topup_points(
    cached_rows: list[_CachedMarketRow],
    topup_meta: dict[str, Any],
    topup_points: list[dict[str, Any]],
    target_start: date,
    target_end: date,
) -> ChartResponse:
    by_date: dict[str, dict[str, Any]] = {}
    currency = str(topup_meta.get("currency") or "")
    for quoted_at, open_val, high_val, low_val, close_val, row_currency, _updated_at in cached_rows:
        row_date = quoted_at.date()
        if not currency and row_currency:
            currency = row_currency
        if target_start <= row_date <= target_end:
            point = _db_row_to_point(quoted_at, open_val, high_val, low_val, close_val)
            by_date[point["fecha"]] = point
    for point in topup_points:
        raw_date = str(point.get("fecha", ""))[:10]
        try:
            point_date = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if target_start <= point_date <= target_end:
            by_date[raw_date] = point
    ordered = [by_date[key] for key in sorted(by_date)]
    merged_meta = dict(topup_meta)
    if not merged_meta.get("currency"):
        merged_meta["currency"] = currency or "EUR"
    return merged_meta, ordered


def _get_intraday_chart(
    instrument_id: UUID | None,
    ticker: str,
    *,
    range_name: str,
    interval: str,
    start: str | None,
    end: str | None,
    fetch_chart: ChartFetcher,
) -> ChartResponse:
    ttl = _intraday_ttl_seconds()
    cache_key = (instrument_id, ticker, range_name, interval, start, end)
    now_mono = time.monotonic()
    if ttl > 0:
        with _CACHE_LOCK:
            cached = _INTRADAY_CACHE.get(cache_key)
            if cached is not None and (now_mono - cached.fetched_at) < ttl:
                _INTRADAY_CACHE.move_to_end(cache_key)
                return _clone_chart_response((cached.meta, cached.points))

    meta, points = _coalesced_fetch(
        fetch_chart,
        ticker,
        range_name=range_name,
        interval=interval,
        start=start,
        end=end,
    )
    if ttl > 0 and points:
        stored_meta, stored_points = _clone_chart_response((meta, points))
        with _CACHE_LOCK:
            _INTRADAY_CACHE[cache_key] = _IntradayEntry(
                meta=stored_meta,
                points=stored_points,
                fetched_at=time.monotonic(),
            )
            _INTRADAY_CACHE.move_to_end(cache_key)
            while len(_INTRADAY_CACHE) > _MAX_MEMORY_ENTRIES:
                _INTRADAY_CACHE.popitem(last=False)
    return meta, points


def get_instrument_chart(
    instrument: Instrument | None,
    ticker: str,
    *,
    range_name: str = "1y",
    interval: str = "1d",
    start: str | None = None,
    end: str | None = None,
    fetch_chart: ChartFetcher = default_yahoo_chart,
) -> ChartResponse:
    """Fetch a single instrument chart using PostgreSQL persistence or short-TTL intraday cache."""
    instrument_id: UUID | None = getattr(instrument, "pk", None) if instrument is not None else None
    if interval in INTRADAY_INTERVALS:
        return _get_intraday_chart(
            instrument_id,
            ticker,
            range_name=range_name,
            interval=interval,
            start=start,
            end=end,
            fetch_chart=fetch_chart,
        )

    granularity = PERSISTENT_INTERVAL_GRANULARITY.get(interval)
    bounds = resolve_chart_bounds(range_name, start, end)
    if instrument_id is None or granularity is None or bounds is None:
        return _coalesced_fetch(
            fetch_chart,
            ticker,
            range_name=range_name,
            interval=interval,
            start=start,
            end=end,
        )

    target_start, target_end = bounds
    today = timezone.localdate()
    grace = timedelta(days=_GRACE_DAYS[interval])
    query_start_dt = _date_to_utc_datetime(target_start - grace)
    query_end_dt = _date_to_utc_datetime(target_end)

    cached_rows = list(
        MarketPrice.objects.filter(
            instrument_id=instrument_id,
            granularity=granularity,
            source="yahoo",
            quoted_at__gte=query_start_dt,
            quoted_at__lte=query_end_dt,
        )
        .order_by("quoted_at")
        .values_list("quoted_at", "open", "high", "low", "close", "currency", "updated_at")
    )
    now_dt = timezone.now()
    now_mono = time.monotonic()
    status, topup_start = _evaluate_cached_rows(
        instrument_id,
        interval,
        granularity,
        cached_rows,
        target_start,
        target_end,
        today,
        now_dt,
        now_mono,
        _daily_ttl_seconds(),
    )
    if status == "hit":
        return _filter_rows_to_points(cached_rows, target_start, target_end)

    if status == "topup" and topup_start is not None:
        try:
            topup_meta, topup_points = _coalesced_fetch(
                fetch_chart,
                ticker,
                range_name=range_name,
                interval=interval,
                start=topup_start.isoformat(),
                end=target_end.isoformat(),
            )
        except MarketDataError:
            # Degrade gracefully to cached history if a trailing refresh fails.
            return _filter_rows_to_points(cached_rows, target_start, target_end)
        now_write = timezone.now()
        new_rows = _build_market_price_rows(
            instrument_id, granularity, topup_meta, topup_points, now_write
        )
        _upsert_market_prices(new_rows)
        if new_rows:
            currency = str(
                topup_meta.get("currency") or (cached_rows[-1][5] if cached_rows else "EUR")
            )
            _set_coverage(instrument_id, granularity, target_start, target_end, currency, today)
        return _merge_cached_and_topup_points(
            cached_rows, topup_meta, topup_points, target_start, target_end
        )

    meta, points = _coalesced_fetch(
        fetch_chart,
        ticker,
        range_name=range_name,
        interval=interval,
        start=start,
        end=end,
    )
    now_write = timezone.now()
    new_rows = _build_market_price_rows(instrument_id, granularity, meta, points, now_write)
    _upsert_market_prices(new_rows)
    if new_rows:
        currency = new_rows[0].currency
        _set_coverage(instrument_id, granularity, target_start, target_end, currency, today)
    return meta, points


def get_batch_instrument_charts(
    requests_by_asset: dict[str, tuple[Instrument | None, str]],
    *,
    range_name: str = "1y",
    interval: str = "1d",
    start: str | None = None,
    end: str | None = None,
    fetch_chart: ChartFetcher = default_yahoo_chart,
) -> dict[str, ChartResponse]:
    """Fetch charts for many instruments with batched DB reads/writes and network threads."""
    if not requests_by_asset:
        return {}

    granularity = PERSISTENT_INTERVAL_GRANULARITY.get(interval)
    bounds = resolve_chart_bounds(range_name, start, end)
    can_use_db = granularity is not None and bounds is not None
    today = timezone.localdate()

    results: dict[str, ChartResponse] = {}
    cached_by_asset: dict[str, list[_CachedMarketRow]] = {}
    to_fetch: dict[str, tuple[str, str, str | None, str | None, str]] = {}

    if can_use_db:
        assert granularity is not None and bounds is not None
        target_start, target_end = bounds
        grace = timedelta(days=_GRACE_DAYS[interval])
        query_start_dt = _date_to_utc_datetime(target_start - grace)
        query_end_dt = _date_to_utc_datetime(target_end)

        db_instrument_ids = list(
            {
                inst.pk
                for inst, _ticker in requests_by_asset.values()
                if inst is not None and getattr(inst, "pk", None) is not None
            }
        )
        rows_by_instrument: dict[UUID, list[_CachedMarketRow]] = {}
        if db_instrument_ids:
            db_rows = (
                MarketPrice.objects.filter(
                    instrument_id__in=db_instrument_ids,
                    granularity=granularity,
                    source="yahoo",
                    quoted_at__gte=query_start_dt,
                    quoted_at__lte=query_end_dt,
                )
                .order_by("instrument_id", "quoted_at")
                .values_list(
                    "instrument_id",
                    "quoted_at",
                    "open",
                    "high",
                    "low",
                    "close",
                    "currency",
                    "updated_at",
                )
            )
            for (
                inst_id,
                quoted_at,
                open_val,
                high_val,
                low_val,
                close_val,
                currency,
                updated_at,
            ) in db_rows:
                rows_by_instrument.setdefault(inst_id, []).append(
                    (quoted_at, open_val, high_val, low_val, close_val, currency, updated_at)
                )

        now_dt = timezone.now()
        now_mono = time.monotonic()
        ttl_seconds = _daily_ttl_seconds()
        for asset, (inst, ticker) in requests_by_asset.items():
            target_inst_id: UUID | None = getattr(inst, "pk", None) if inst is not None else None
            if target_inst_id is None:
                to_fetch[asset] = (ticker, "direct", start, end, range_name)
                continue
            inst_rows = rows_by_instrument.get(target_inst_id, [])
            status, topup_start = _evaluate_cached_rows(
                target_inst_id,
                interval,
                granularity,
                inst_rows,
                target_start,
                target_end,
                today,
                now_dt,
                now_mono,
                ttl_seconds,
            )
            if status == "hit":
                results[asset] = _filter_rows_to_points(inst_rows, target_start, target_end)
            elif status == "topup" and topup_start is not None:
                cached_by_asset[asset] = inst_rows
                to_fetch[asset] = (
                    ticker,
                    "topup",
                    topup_start.isoformat(),
                    target_end.isoformat(),
                    range_name,
                )
            else:
                to_fetch[asset] = (ticker, "miss", start, end, range_name)
    else:
        for asset, (_inst, ticker) in requests_by_asset.items():
            to_fetch[asset] = (ticker, "direct", start, end, range_name)

    if not to_fetch:
        return results

    def _fetch_one(
        asset: str, spec: tuple[str, str, str | None, str | None, str]
    ) -> tuple[str, ChartResponse | None]:
        ticker, _mode, fetch_start, fetch_end, fetch_range = spec
        try:
            return asset, _coalesced_fetch(
                fetch_chart,
                ticker,
                range_name=fetch_range,
                interval=interval,
                start=fetch_start,
                end=fetch_end,
            )
        except MarketDataError:
            return asset, None

    fetched: dict[str, ChartResponse | None] = {}
    if len(to_fetch) == 1:
        asset, spec = next(iter(to_fetch.items()))
        _, response = _fetch_one(asset, spec)
        fetched[asset] = response
    else:
        with ThreadPoolExecutor(max_workers=min(6, len(to_fetch))) as executor:
            futures = {
                executor.submit(_fetch_one, asset, spec): asset for asset, spec in to_fetch.items()
            }
            for future in as_completed(futures):
                asset, response = future.result()
                fetched[asset] = response

    now_write = timezone.now()
    rows_to_upsert: list[MarketPrice] = []
    for asset, spec in to_fetch.items():
        _ticker, mode, _fetch_start, _fetch_end, _fetch_range = spec
        inst, _ = requests_by_asset[asset]
        write_inst_id: UUID | None = getattr(inst, "pk", None) if inst is not None else None
        response = fetched.get(asset)
        if response is None:
            if mode == "topup" and bounds is not None and asset in cached_by_asset:
                results[asset] = _filter_rows_to_points(
                    cached_by_asset[asset], bounds[0], bounds[1]
                )
            continue
        meta, points = response
        if mode in {"miss", "topup"} and write_inst_id is not None and granularity is not None:
            assert bounds is not None
            new_rows = _build_market_price_rows(write_inst_id, granularity, meta, points, now_write)
            rows_to_upsert.extend(new_rows)
            if mode == "topup":
                cached_rows = cached_by_asset[asset]
                if new_rows:
                    currency = str(
                        meta.get("currency") or (cached_rows[-1][5] if cached_rows else "EUR")
                    )
                    _set_coverage(write_inst_id, granularity, bounds[0], bounds[1], currency, today)
                results[asset] = _merge_cached_and_topup_points(
                    cached_rows, meta, points, bounds[0], bounds[1]
                )
            else:
                if new_rows:
                    _set_coverage(
                        write_inst_id,
                        granularity,
                        bounds[0],
                        bounds[1],
                        new_rows[0].currency,
                        today,
                    )
                results[asset] = (meta, points)
        else:
            results[asset] = (meta, points)

    _upsert_market_prices(rows_to_upsert)
    return results
