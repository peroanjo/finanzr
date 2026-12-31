"""Reference benchmark resolution and persistent daily close cache."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.analytics.models import AnalyticsBenchmark, BenchmarkPrice
from apps.api.analytics_catalog import CURATED_BENCHMARKS, CURATED_BENCHMARKS_BY_KEY
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.projection import identifier
from apps.api.report_fx import ReportFx
from apps.api.sharing import visible_accounts_for_workspace
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import Instrument, InstrumentIdentifier, MarketPrice
from apps.market_data.yahoo import MarketDataError
from apps.market_data.yahoo import chart as yahoo_chart
from apps.workspaces.models import Workspace
from finanzr.domain.money import ZERO, decimal

_TICKER_RE = re.compile(r"^[A-Za-z0-9^.=_-]{1,40}$")
_RECENT_FETCH_TTL_SECONDS = 900.0
_RECENT_BENCHMARK_FETCHES: dict[tuple[str, date, date], float] = {}


@dataclass(frozen=True, slots=True)
class BenchmarkSpec:
    ref: str
    name: str
    ticker: str
    currency: str
    return_type: str
    source: str  # "preset" | "custom" | "instrument"
    instrument_id: UUID | None = None


def normalize_ticker(raw: str) -> str:
    value = raw.strip().upper()
    if not value or not _TICKER_RE.match(value):
        raise ValueError("Invalid Yahoo Finance ticker symbol")
    return value


def benchmark_row(item: AnalyticsBenchmark) -> dict[str, Any]:
    return {
        "id": str(item.pk),
        "ref": f"custom:{item.pk}",
        "name": item.name,
        "ticker": item.ticker,
        "currency": item.currency,
        "return_type": item.return_type,
        "created_by_id": str(item.created_by_id) if item.created_by_id else None,
    }


def catalog_benchmarks(workspace: Workspace) -> dict[str, Any]:
    """Build curated, workspace-custom, and catalog-instrument benchmark lists."""
    custom_rows = [
        benchmark_row(item)
        for item in AnalyticsBenchmark.objects.filter(workspace=workspace).order_by(
            "name", "ticker"
        )
    ]

    # Include any workspace catalog instrument that has a Yahoo ticker (even with 0 open shares)
    inst_rows: list[dict[str, Any]] = []
    seen_ids: set[UUID] = set()
    for kind in Instrument.Kind.values:
        for inst in workspace_instruments_for_workspace(workspace, kind):
            if inst.pk in seen_ids:
                continue
            ticker = identifier(inst, InstrumentIdentifier.Scheme.YAHOO)
            if not ticker:
                continue
            seen_ids.add(inst.pk)
            inst_rows.append(
                {
                    "ref": f"instrument:{inst.pk}",
                    "id": str(inst.pk),
                    "name": inst.name,
                    "ticker": ticker,
                    "kind": inst.kind,
                    "currency": inst.quote_currency or "EUR",
                    "return_type": AnalyticsBenchmark.ReturnType.PRICE_RETURN,
                }
            )
    inst_rows.sort(key=lambda item: str(item["name"]).lower())

    return {
        "curated": [item.as_dict() for item in CURATED_BENCHMARKS],
        "custom": custom_rows,
        "instruments": inst_rows,
    }


def resolve_benchmark_ref(workspace: Workspace, ref: str) -> BenchmarkSpec | None:
    """Resolve ``preset:<key>``, ``custom:<uuid>``, or ``instrument:<uuid>``."""
    raw = str(ref or "").strip()
    if raw.startswith("preset:"):
        key = raw.split(":", 1)[1]
        preset = CURATED_BENCHMARKS_BY_KEY.get(key)
        if preset is None:
            return None
        return BenchmarkSpec(
            ref=preset.ref,
            name=preset.name,
            ticker=preset.ticker,
            currency=preset.currency,
            return_type=preset.return_type,
            source="preset",
        )

    if raw.startswith("custom:"):
        try:
            uid = UUID(raw.split(":", 1)[1])
        except ValueError:
            return None
        item = AnalyticsBenchmark.objects.filter(workspace=workspace, pk=uid).first()
        if item is None:
            return None
        return BenchmarkSpec(
            ref=f"custom:{item.pk}",
            name=item.name,
            ticker=item.ticker,
            currency=item.currency,
            return_type=item.return_type,
            source="custom",
        )

    if raw.startswith("instrument:"):
        try:
            uid = UUID(raw.split(":", 1)[1])
        except ValueError:
            return None
        inst = (
            Instrument.objects.filter(pk=uid)
            .filter(
                Q(transactions__account__in=visible_accounts_for_workspace(workspace))
                | Q(workspace_links__workspace=workspace)
            )
            .prefetch_related("identifiers")
            .distinct()
            .first()
        )
        if inst is None:
            return None
        ticker = identifier(inst, InstrumentIdentifier.Scheme.YAHOO)
        if not ticker:
            return None
        return BenchmarkSpec(
            ref=f"instrument:{inst.pk}",
            name=inst.name,
            ticker=ticker,
            currency=inst.quote_currency or "EUR",
            return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
            source="instrument",
            instrument_id=inst.pk,
        )

    return None


def _upsert_benchmark_prices(
    ticker: str,
    rows: list[tuple[date, Decimal, str]],
) -> None:
    if not rows:
        return
    dates = [d for d, _, _ in rows]
    existing = {
        item.price_date: item
        for item in BenchmarkPrice.objects.filter(ticker=ticker, price_date__in=dates)
    }
    to_create: list[BenchmarkPrice] = []
    to_update: list[BenchmarkPrice] = []
    now = timezone.now()
    for price_date, close, currency in rows:
        current = existing.get(price_date)
        if current is None:
            to_create.append(
                BenchmarkPrice(
                    ticker=ticker,
                    price_date=price_date,
                    close=close,
                    currency=currency,
                )
            )
        elif current.close != close or current.currency != currency:
            current.close = close
            current.currency = currency
            current.updated_at = now
            to_update.append(current)
    with transaction.atomic():
        if to_create:
            BenchmarkPrice.objects.bulk_create(to_create, ignore_conflicts=True)
        if to_update:
            BenchmarkPrice.objects.bulk_update(to_update, ("close", "currency", "updated_at"))


def _cached_prices_for_spec(
    spec: BenchmarkSpec,
    *,
    start_date: date,
    end_date: date,
) -> list[tuple[date, Decimal, str]]:
    merged: dict[date, tuple[Decimal, str]] = {}

    if spec.instrument_id is not None:
        market_rows = (
            MarketPrice.objects.filter(
                instrument_id=spec.instrument_id,
                granularity__in=(MarketPrice.Granularity.DAY, MarketPrice.Granularity.SPOT),
                quoted_at__date__gte=start_date - timedelta(days=7),
                quoted_at__date__lte=end_date,
            )
            .order_by("quoted_at")
            .values_list("quoted_at", "close", "currency")
        )
        for quoted_at, close, curr in market_rows:
            merged[quoted_at.date()] = (close, curr or spec.currency)

    for row in BenchmarkPrice.objects.filter(
        ticker=spec.ticker,
        price_date__gte=start_date - timedelta(days=7),
        price_date__lte=end_date,
    ).order_by("price_date"):
        merged[row.price_date] = (row.close, row.currency or spec.currency)

    return [(d, val[0], val[1]) for d, val in sorted(merged.items())]


def fetch_benchmark_prices(
    spec: BenchmarkSpec,
    *,
    workspace: Workspace,
    fx: ReportFx,
    start_date: date | None,
    end_date: date,
    currency_mode: str = "base",
    allow_remote_fetch: bool = True,
) -> list[tuple[date, Decimal]]:
    """Return dated benchmark closes in either workspace base or native currency."""
    effective_start = start_date or (end_date - timedelta(days=365 * 5))
    cached = _cached_prices_for_spec(spec, start_date=effective_start, end_date=end_date)

    needs_fetch = False
    fetch_key = (spec.ticker, effective_start, end_date)
    now_mono = time.monotonic()
    last_attempt = _RECENT_BENCHMARK_FETCHES.get(fetch_key)
    recently_attempted = (
        last_attempt is not None and (now_mono - last_attempt) < _RECENT_FETCH_TTL_SECONDS
    )
    if allow_remote_fetch and not recently_attempted:
        if len(cached) < 2:
            needs_fetch = True
        else:
            first_cached = cached[0][0]
            last_cached = cached[-1][0]
            if first_cached > effective_start + timedelta(days=14):
                needs_fetch = True
            elif last_cached < min(end_date, timezone.localdate()) - timedelta(days=5):
                needs_fetch = True

    if needs_fetch:
        _RECENT_BENCHMARK_FETCHES[fetch_key] = now_mono
        fetch_start = (effective_start - timedelta(days=10)).isoformat()
        fetch_end = end_date.isoformat()
        try:
            meta, points = yahoo_chart(
                spec.ticker,
                interval="1d",
                start=fetch_start,
                end=fetch_end,
            )
        except MarketDataError:
            meta, points = {}, []

        if points:
            raw_curr = str(meta.get("currency") or spec.currency or "USD")
            try:
                norm_curr = normalize_currency(raw_curr, default=spec.currency)
            except CurrencyConversionError:
                norm_curr = spec.currency
            to_store: list[tuple[date, Decimal, str]] = []
            for pt in points:
                raw_date = str(pt.get("fecha") or "")[:10]
                raw_close = pt.get("close")
                if len(raw_date) != 10 or raw_close is None:
                    continue
                close_dec = decimal(raw_close)
                if close_dec <= ZERO:
                    continue
                # GBp (pence) prices on LSE ETFs like CSPX.L if ever returned in pence
                store_curr = norm_curr
                if raw_curr == "GBp":
                    close_dec = close_dec / Decimal("100")
                    store_curr = "GBP"
                to_store.append((date.fromisoformat(raw_date), close_dec, store_curr))
            if to_store:
                _upsert_benchmark_prices(spec.ticker, to_store)
                cached = _cached_prices_for_spec(
                    spec, start_date=effective_start, end_date=end_date
                )

    if not cached:
        return []

    if currency_mode != "native":
        fx.prefetch((workspace, curr, price_date) for price_date, _close, curr in cached)

    converted: list[tuple[date, Decimal]] = []
    for price_date, close, curr in cached:
        if close <= ZERO:
            continue
        if currency_mode == "native":
            converted.append((price_date, close))
            continue
        try:
            rate = fx.conversion(workspace, curr, price_date).rate
        except CurrencyConversionError:
            rate = Decimal("1")
        converted.append((price_date, close * rate))
    return converted


def lookup_yahoo_benchmark_meta(ticker: str) -> tuple[str, str]:
    """Fetch display name and currency for a Yahoo ticker, with graceful fallback."""
    try:
        meta, _points = yahoo_chart(ticker, range_name="1m", interval="1d")
    except MarketDataError:
        return ticker, "USD"
    name = str(meta.get("longName") or meta.get("shortName") or ticker).strip()[:160]
    raw_curr = str(meta.get("currency") or "USD")
    if raw_curr == "GBp":
        return name, "GBP"
    try:
        currency = normalize_currency(raw_curr, default="USD")
    except CurrencyConversionError:
        currency = "USD"
    return name, currency
