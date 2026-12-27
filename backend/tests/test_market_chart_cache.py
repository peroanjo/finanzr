"""Focused regression, parity, and caching tests for Phase 1 chart optimizations."""

from __future__ import annotations

import gzip
import http.client
import json
import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from apps.accounts.models import Account
from apps.api import market_views, performance_queries, performance_views
from apps.market_data import fx, history, yahoo
from apps.market_data.models import (
    FxRate,
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceFxOverride,
    WorkspaceInstrument,
)
from apps.market_data.services import update_instrument
from apps.market_data.yahoo import MarketDataError
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from tests.section_helpers import section_for, section_url

pytestmark = pytest.mark.django_db


def _trading_days(end_date: date, count: int) -> list[date]:
    days: list[date] = []
    cursor = end_date
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    days.reverse()
    return days


def _trading_days_between(start_date: date, end_date: date) -> list[date]:
    days: list[date] = []
    cursor = start_date
    while cursor <= end_date:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _workspace_client(slug: str, *, base_currency: str = "EUR") -> tuple[Workspace, APIClient]:
    ws = Workspace.objects.create(name=slug, slug=slug, base_currency=base_currency)
    user = User.objects.create_user(email=f"{slug}@example.com", password="password123")
    WorkspaceMembership.objects.create(workspace=ws, user=user, role="owner")
    client = APIClient()
    client.force_authenticate(user=user)
    session = client.session
    session["active_workspace_id"] = str(ws.pk)
    session.save()
    return ws, client


def _create_instrument(
    ws: Workspace,
    *,
    kind: str,
    identity: str,
    ticker: str,
    currency: str = "USD",
) -> Instrument:
    inst = Instrument.objects.create(kind=kind, name=f"Synth {identity}", quote_currency=currency)
    scheme = (
        InstrumentIdentifier.Scheme.CRYPTO_SYMBOL
        if kind == Instrument.Kind.CRYPTO
        else InstrumentIdentifier.Scheme.ISIN
    )
    InstrumentIdentifier.objects.create(
        instrument=inst, scheme=scheme, value=identity, venue="", is_primary=True
    )
    InstrumentIdentifier.objects.create(
        instrument=inst,
        scheme=InstrumentIdentifier.Scheme.YAHOO,
        value=ticker,
        venue="",
        is_primary=True,
    )
    WorkspaceInstrument.objects.create(workspace=ws, instrument=inst)
    return inst


# ---------------------------------------------------------------------------
# 1. FX batching parity & query-budget tests
# ---------------------------------------------------------------------------


def test_rates_to_base_matches_per_date_precedence_with_two_queries() -> None:
    """Batch FX lookup matches _stored_conversion across overrides, inverses, sources, and GBp."""
    ws = Workspace.objects.create(name="FX Parity", slug="fx-parity", base_currency="EUR")
    foreign = Workspace.objects.create(name="FX Foreign", slug="fx-foreign", base_currency="EUR")

    # Seed complex provider & override combinations over a 30-day span.
    base_day = date(2026, 6, 1)
    # Direct provider yahoo vs non-yahoo tie on day 0
    FxRate.objects.create(
        quote_currency="USD",
        base_currency="EUR",
        rate_date=base_day,
        rate=Decimal("0.88"),
        source="ecb",
    )
    FxRate.objects.create(
        quote_currency="USD",
        base_currency="EUR",
        rate_date=base_day,
        rate=Decimal("0.90"),
        source="yahoo",
    )
    # Inverse provider only on day 10 (outside 7-day window of day 0)
    FxRate.objects.create(
        quote_currency="EUR",
        base_currency="USD",
        rate_date=base_day + timedelta(days=10),
        rate=Decimal("1.25"),
        source="yahoo",
    )
    # Direct workspace override on day 2
    WorkspaceFxOverride.objects.create(
        workspace=ws,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=base_day + timedelta(days=2),
        rate=Decimal("0.95"),
        source="manual",
    )
    # Inverse workspace override on day 3 (direct override on day 2 must STILL beat it within 7d!)
    WorkspaceFxOverride.objects.create(
        workspace=ws,
        quote_currency="EUR",
        base_currency="USD",
        rate_date=base_day + timedelta(days=3),
        rate=Decimal("1.10"),
        source="manual",
    )
    # Foreign workspace override must never affect ws
    WorkspaceFxOverride.objects.create(
        workspace=foreign,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=base_day + timedelta(days=10),
        rate=Decimal("0.50"),
        source="manual",
    )

    # Requested dates covering direct provider, direct override, inverse override after 7d,
    # and inverse provider.
    test_dates = [
        base_day,
        base_day + timedelta(days=2),
        base_day + timedelta(days=3),
        base_day + timedelta(days=9),
        base_day + timedelta(days=10),
        base_day + timedelta(days=12),
    ]

    expected = {d: fx._stored_conversion("USD", "EUR", d, workspace=ws) for d in test_dates}
    assert all(v is not None for v in expected.values())

    with CaptureQueriesContext(connection) as ctx:
        actual = fx.rates_to_base("USD", "EUR", test_dates, workspace=ws)

    assert len(ctx) <= 2
    assert actual == expected

    # Verify GBp scaling parity as well (GBp -> GBP * 0.01)
    FxRate.objects.create(
        quote_currency="GBP",
        base_currency="EUR",
        rate_date=base_day,
        rate=Decimal("1.20"),
        source="yahoo",
    )
    gbp_dates = [base_day, base_day + timedelta(days=3)]
    expected_gbp = {d: fx._stored_conversion("GBp", "EUR", d, workspace=ws) for d in gbp_dates}
    actual_gbp = fx.rates_to_base("GBp", "EUR", gbp_dates, workspace=ws)
    assert actual_gbp == expected_gbp
    assert actual_gbp[base_day].rate == Decimal("0.0120")


def test_rates_to_base_250_dates_uses_constant_sql_and_bulk_inserts_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = Workspace.objects.create(name="FX Bulk", slug="fx-bulk", base_currency="EUR")
    days = _trading_days(date(2026, 6, 30), 250)
    # Pre-seed half the days so bulk_create(..., ignore_conflicts=True) handles overlap safely.
    FxRate.objects.bulk_create(
        [
            FxRate(
                quote_currency="USD",
                base_currency="EUR",
                rate_date=d,
                rate=Decimal("0.91"),
                source="yahoo",
            )
            for d in days[:125]
        ]
    )

    monkeypatch.setattr(
        fx,
        "yahoo_chart",
        lambda *_args, **_kwargs: (
            {"currency": "EUR"},
            [{"fecha": d.isoformat(), "precio": 0.92} for d in days[110:]],
        ),
    )

    with CaptureQueriesContext(connection) as ctx:
        resolved = fx.rates_to_base("USD", "EUR", days, workspace=ws)

    assert len(resolved) == 250
    assert resolved[days[0]].rate == Decimal("0.91")
    assert resolved[days[-1]].rate == Decimal("0.92")
    # 2 reads + bulk_create (bounded even on SQLite bind limits, way below 250)
    assert len(ctx) <= 15

    # Warm lookup must execute at most 2 SQL queries for all 250 dates and stay stable
    with CaptureQueriesContext(connection) as warm_ctx:
        warm = fx.rates_to_base("USD", "EUR", days, workspace=ws)
    assert len(warm_ctx) <= 2
    assert warm[days[0]].rate == Decimal("0.91")
    assert warm[days[-1]].rate == Decimal("0.92")
    assert fx.rates_to_base("USD", "EUR", days, workspace=ws) == warm


# ---------------------------------------------------------------------------
# 2. Persistent PostgreSQL/DB chart cache tests
# ---------------------------------------------------------------------------


def test_market_chart_persists_daily_candles_and_serves_warm_and_subrange_from_db(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-cache-db")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-CACHE-1", ticker="SYNT1.DE", currency="EUR"
    )
    today = timezone.localdate()
    days_1y = _trading_days_between(today - timedelta(days=365), today)
    calls: list[dict[str, Any]] = []

    def fake_chart(ticker: str, **kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        calls.append({"ticker": ticker, **kwargs})
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": d.isoformat(),
                    "precio": 100.0 + i,
                    "open": 99.0 + i,
                    "high": 101.0 + i,
                    "low": 98.0 + i,
                    "close": 100.0 + i,
                }
                for i, d in enumerate(days_1y)
            ],
        )

    monkeypatch.setattr(market_views, "yahoo_chart", fake_chart)

    # 1. Cold 1y request hits Yahoo once and persists DAY rows
    section = section_for(ws, "stocks_etfs")
    cold = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert cold.status_code == 200
    assert len(calls) == 1
    assert MarketPrice.objects.filter(
        instrument=stock, granularity=MarketPrice.Granularity.DAY, source="yahoo"
    ).count() == len(days_1y)

    # 2. Warm 1y request makes 0 Yahoo calls and returns identical payload
    warm = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert warm.status_code == 200
    assert len(calls) == 1
    assert warm.json() == cold.json()

    # 3. Cross-worker simulation (empty in-memory coverage): DB updated_at still yields a HIT
    history.clear_memory_caches()
    cross_worker = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert cross_worker.status_code == 200
    assert len(calls) == 1
    assert cross_worker.json() == cold.json()

    # 4. Shorter range 6m after 1y makes 0 Yahoo calls and returns the 6m slice
    subrange = client.get(section_url(section, f"chart/{stock.pk}?range=6m&interval=1d"))
    assert subrange.status_code == 200
    assert len(calls) == 1
    assert 0 < len(subrange.json()["data"]) < len(cold.json()["data"])


def test_market_chart_incremental_topup_and_graceful_fallback_on_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-cache-topup")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-TOPUP-1", ticker="TOPUP.DE", currency="EUR"
    )
    today = timezone.localdate()
    days_1y = _trading_days_between(today - timedelta(days=365), today - timedelta(days=2))

    # Pre-seed stale DB rows (updated 2 hours ago)
    stale_time = timezone.now() - timedelta(hours=2)
    MarketPrice.objects.bulk_create(
        [
            MarketPrice(
                instrument=stock,
                quoted_at=datetime(d.year, d.month, d.day, 0, 0, tzinfo=UTC),
                granularity=MarketPrice.Granularity.DAY,
                open=Decimal("100"),
                high=Decimal("102"),
                low=Decimal("99"),
                close=Decimal("101"),
                currency="EUR",
                source="yahoo",
            )
            for d in days_1y
        ]
    )
    MarketPrice.objects.filter(instrument=stock).update(updated_at=stale_time)

    # 1. If trailing top-up fails with MarketDataError, gracefully serve cached DB rows
    monkeypatch.setattr(
        market_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(MarketDataError("provider down")),
    )
    section = section_for(ws, "stocks_etfs")
    degraded = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert degraded.status_code == 200
    assert len(degraded.json()["data"]) >= 200

    # 2. When provider recovers, top-up only fetches trailing dates via start/end
    topup_calls: list[dict[str, Any]] = []

    def topup_chart(ticker: str, **kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        topup_calls.append({"ticker": ticker, **kwargs})
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": today.isoformat(),
                    "precio": 155.0,
                    "open": 150.0,
                    "high": 156.0,
                    "low": 149.0,
                    "close": 155.0,
                }
            ],
        )

    monkeypatch.setattr(market_views, "yahoo_chart", topup_chart)
    refreshed = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert refreshed.status_code == 200
    assert len(topup_calls) == 1
    assert topup_calls[0]["start"] is not None
    assert topup_calls[0]["end"] == today.isoformat()
    # Top-up start is near the end of the series, not a full 1y window
    assert (today - date.fromisoformat(topup_calls[0]["start"])).days <= 20
    assert refreshed.json()["data"][-1] == {
        "date": today.isoformat(),
        "open": 150.0,
        "high": 156.0,
        "low": 149.0,
        "close": 155.0,
    }


def test_disjoint_custom_ranges_do_not_falsely_cover_unfetched_middle_gap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-disjoint")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-GAP-1", ticker="GAP.DE", currency="EUR"
    )
    calls: list[tuple[str | None, str | None]] = []

    def fake_chart(
        _ticker: str,
        *,
        start: str | None = None,
        end: str | None = None,
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        calls.append((start, end))
        assert start is not None and end is not None
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": start,
                    "precio": 100.0,
                    "open": 100,
                    "high": 100,
                    "low": 100,
                    "close": 100,
                },
                {
                    "fecha": end,
                    "precio": 105.0,
                    "open": 105,
                    "high": 105,
                    "low": 105,
                    "close": 105,
                },
            ],
        )

    monkeypatch.setattr(market_views, "yahoo_chart", fake_chart)

    section = section_for(ws, "stocks_etfs")
    r1 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2024-01-02&end=2024-02-02&interval=1d")
    )
    r2 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2026-01-02&end=2026-02-02&interval=1d")
    )
    # Middle unfetched range MUST miss and fetch from Yahoo
    r3 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2025-01-02&end=2025-02-02&interval=1d")
    )

    assert r1.status_code == r2.status_code == r3.status_code == 200
    assert len(calls) == 3


def test_ticker_update_and_spot_refresh_invalidate_cached_chart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-invalidate")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-INV-1", ticker="OLD.DE", currency="EUR"
    )
    today = timezone.localdate()
    days = _trading_days(today, 250)
    calls: list[str] = []

    def fake_chart(ticker: str, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        calls.append(ticker)
        price = 100.0 if ticker == "OLD.DE" else 200.0
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": d.isoformat(),
                    "precio": price,
                    "open": price,
                    "high": price,
                    "low": price,
                    "close": price,
                }
                for d in days
            ],
        )

    monkeypatch.setattr(market_views, "yahoo_chart", fake_chart)

    section = section_for(ws, "stocks_etfs")
    first = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert first.status_code == 200
    assert first.json()["data"][-1]["close"] == 100.0
    assert calls == ["OLD.DE"]

    # Manual price refresh marks freshness invalidated -> next chart call checks Yahoo
    monkeypatch.setattr(market_views, "quote_price", lambda _ticker: (101.0, "EUR"))
    refresh_resp = client.post(section_url(section, "prices/fetch"))
    assert refresh_resp.status_code == 200
    after_refresh = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert after_refresh.status_code == 200
    assert len(calls) == 2

    # Updating Yahoo ticker purges cached historical rows so new ticker prices are served
    update_instrument(
        ws,
        stock,
        {
            "name": stock.name,
            "quote_currency": "EUR",
            "identifiers": [
                {"scheme": "isin", "value": "SYNTH-INV-1", "venue": "", "is_primary": True},
                {"scheme": "yahoo", "value": "NEW.DE", "venue": "", "is_primary": True},
            ],
        },
    )
    assert (
        MarketPrice.objects.filter(
            instrument=stock, granularity=MarketPrice.Granularity.DAY, source="yahoo"
        ).count()
        == 0
    )
    after_rename = client.get(section_url(section, f"chart/{stock.pk}?range=1y&interval=1d"))
    assert after_rename.status_code == 200
    assert after_rename.json()["ticker"] == "NEW.DE"
    assert after_rename.json()["data"][-1]["close"] == 200.0


# ---------------------------------------------------------------------------
# 3. Intraday cache & singleflight coalescing tests
# ---------------------------------------------------------------------------


def test_intraday_chart_uses_short_ttl_cache_and_coalesces_concurrent_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-intraday")
    crypto = _create_instrument(
        ws, kind=Instrument.Kind.CRYPTO, identity="SYNTHETH", ticker="SYNTHETH-EUR", currency="EUR"
    )
    calls = {"count": 0}
    barrier = threading.Event()
    entered = threading.Event()

    def slow_chart(*_args: Any, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        calls["count"] += 1
        entered.set()
        barrier.wait(timeout=2)
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": "2026-07-20T12:00+00:00",
                    "precio": 2500.0,
                    "open": 2490.0,
                    "high": 2510.0,
                    "low": 2480.0,
                    "close": 2500.0,
                }
            ],
        )

    results: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    def worker() -> None:
        results.append(
            history.get_instrument_chart(
                crypto,
                "SYNTHETH-EUR",
                range_name="1m",
                interval="1h",
                fetch_chart=slow_chart,
            )
        )

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    assert entered.wait(timeout=2)
    t2.start()
    # Give second thread a brief moment to join the inflight wait
    threading.Event().wait(0.05)
    barrier.set()
    t1.join(timeout=2)
    t2.join(timeout=2)

    assert len(results) == 2
    assert calls["count"] == 1

    # Subsequent HTTP call hits intraday memory cache (still 0 extra calls)
    monkeypatch.setattr(market_views, "yahoo_chart", slow_chart)
    section = section_for(ws, "crypto")
    resp = client.get(section_url(section, f"chart/{crypto.pk}?range=1m&interval=1h"))
    assert resp.status_code == 200
    assert resp.json()["data"][0]["close"] == 2500.0
    assert calls["count"] == 1


# ---------------------------------------------------------------------------
# 4. Performance endpoint batching, FX deduplication, & shared-workspace isolation
# ---------------------------------------------------------------------------


def test_performance_deduplicates_fx_and_serves_warm_from_db_with_shared_owner_fx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    owner = Workspace.objects.create(name="Perf Owner", slug="perf-owner", base_currency="EUR")
    shared, client = _workspace_client("perf-shared", base_currency="EUR")
    shared_account = Account.objects.create(
        workspace=owner, name="Shared Stocks", kind=Account.Kind.STOCKS, currency="EUR"
    )
    AssetShare.objects.create(target=shared, account=shared_account)

    today = timezone.localdate()
    days = _trading_days(today, 250)

    for idx in range(3):
        stock = _create_instrument(
            owner,
            kind=Instrument.Kind.STOCK,
            identity=f"SYNTH-SHR-{idx}",
            ticker=f"SHR{idx}.US",
            currency="USD",
        )
        Transaction.objects.create(
            account=shared_account,
            instrument=stock,
            trade_date=days[0],
            operation_type=Transaction.OperationType.BUY,
            quantity=Decimal("1"),
            unit_price=Decimal("100"),
            net_amount=Decimal("100"),
            base_net_amount=Decimal("80"),
            currency="USD",
            base_currency="EUR",
        )

    # Owner override = 0.80, shared override = 0.50 -> owner override MUST win!
    for scope, rate in ((owner, Decimal("0.80")), (shared, Decimal("0.50"))):
        WorkspaceFxOverride.objects.bulk_create(
            [
                WorkspaceFxOverride(
                    workspace=scope,
                    quote_currency="USD",
                    base_currency="EUR",
                    rate_date=d,
                    rate=rate,
                    source="manual",
                )
                for d in days
            ]
        )

    chart_calls = {"count": 0}

    def fake_chart(*_args: Any, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        chart_calls["count"] += 1
        return (
            {"currency": "USD"},
            [{"fecha": d.isoformat(), "precio": 100.0, "close": 100.0} for d in days],
        )

    fx_calls = {"count": 0}
    real_rates = fx.rates_to_base

    def tracked_rates(*args: Any, **kwargs: Any) -> dict[date, fx.FxConversion]:
        fx_calls["count"] += 1
        return real_rates(*args, **kwargs)

    monkeypatch.setattr(performance_views, "yahoo_chart", fake_chart)
    monkeypatch.setattr(performance_views, "rates_to_base", tracked_rates)

    section = section_for(shared, "stocks_etfs")
    cold = client.get(section_url(section, "performance?account_id=all&range=1y"))
    assert cold.status_code == 200
    assert chart_calls["count"] == 3
    # 3 USD instruments share 1 deduplicated FX call!
    assert fx_calls["count"] == 1
    # 3 stocks * 100 USD * 0.80 (owner override) = 240.0 EUR
    assert cold.json()["data"][-1]["value"] == 240.0

    warm = client.get(section_url(section, "performance?account_id=all&range=1y"))
    assert warm.status_code == 200
    assert chart_calls["count"] == 3  # 0 new Yahoo calls!
    assert warm.json() == cold.json()


# ---------------------------------------------------------------------------
# 5. Yahoo HTTPS Keep-Alive pool tests
# ---------------------------------------------------------------------------


def test_yahoo_keepalive_pool_reuses_connection_decodes_gzip_and_retries_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yahoo._close_pooled_connections()
    created_conns: list[Any] = []

    class FakeResponse:
        def __init__(self, payload: bytes, *, status: int = 200, gzipped: bool = False) -> None:
            self._payload = gzip.compress(payload) if gzipped else payload
            self.status = status
            self._gzipped = gzipped
            self.will_close = False

        def read(self, _amt: int | None = None) -> bytes:
            return self._payload

        def getheader(self, name: str, default: str | None = None) -> str | None:
            if name.lower() == "content-encoding" and self._gzipped:
                return "gzip"
            if name.lower() == "connection":
                return "keep-alive"
            return default

    class FakeHTTPSConnection:
        def __init__(self, host: str, timeout: int, context: Any) -> None:
            self.host = host
            self.timeout = timeout
            self.context = context
            self.sock = object()
            self.requests: list[str] = []
            self.fail_once = False
            self.closed = False
            created_conns.append(self)

        def request(self, method: str, target: str, headers: dict[str, str]) -> None:
            assert method == "GET"
            assert headers.get("Connection") == "keep-alive"
            assert headers.get("Accept-Encoding") == "gzip"
            self.requests.append(target)

        def getresponse(self) -> FakeResponse:
            if self.fail_once:
                self.fail_once = False
                raise http.client.RemoteDisconnected("stale keep-alive")
            return FakeResponse(json.dumps({"ok": True}).encode("utf-8"), gzipped=True)

        def close(self) -> None:
            self.closed = True
            self.sock = None

    monkeypatch.setattr(http.client, "HTTPSConnection", FakeHTTPSConnection)

    try:
        # First call opens connection 1 and returns gzipped JSON
        r1 = yahoo._get("query1.finance.yahoo.com", "/v8/finance/chart/TEST", {"range": "1y"})
        assert r1 == {"ok": True}
        assert len(created_conns) == 1

        # Second call reuses connection 1 (Keep-Alive!)
        r2 = yahoo._get("query1.finance.yahoo.com", "/v8/finance/chart/TEST", {"range": "6m"})
        assert r2 == {"ok": True}
        assert len(created_conns) == 1
        assert len(created_conns[0].requests) == 2

        # Third call hits RemoteDisconnected on stale pooled socket -> retries transparently
        created_conns[0].fail_once = True
        r3 = yahoo._get("query1.finance.yahoo.com", "/v8/finance/chart/TEST", {"range": "1m"})
        assert r3 == {"ok": True}
        assert len(created_conns) == 2
        assert created_conns[0].closed

        # Non-allowlisted host is rejected
        with pytest.raises(MarketDataError):
            yahoo._get("evil.example.com", "/v8/finance/chart/TEST", {})
    finally:
        yahoo._close_pooled_connections()


# ---------------------------------------------------------------------------
# 6. Edge-case regression tests from independent review
# ---------------------------------------------------------------------------


def test_spanning_disjoint_ranges_and_preset_after_disjoint_slices_must_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-spanning-gap")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-SPAN-1", ticker="SPAN.DE", currency="EUR"
    )
    calls: list[dict[str, Any]] = []

    def fake_chart(ticker: str, **kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        calls.append({"ticker": ticker, **kwargs})
        start_s = kwargs.get("start")
        end_s = kwargs.get("end")
        if start_s and end_s:
            days = _trading_days_between(date.fromisoformat(start_s), date.fromisoformat(end_s))
        else:
            bounds = history.resolve_chart_bounds(kwargs.get("range_name", "1y"))
            assert bounds is not None
            days = _trading_days_between(bounds[0], bounds[1])
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": d.isoformat(),
                    "precio": 100.0,
                    "open": 100.0,
                    "high": 100.0,
                    "low": 100.0,
                    "close": 100.0,
                }
                for d in days
            ],
        )

    monkeypatch.setattr(market_views, "yahoo_chart", fake_chart)

    # Repro 1: two disjoint custom ranges, then a spanning range across both
    section = section_for(ws, "stocks_etfs")
    r1 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2024-01-02&end=2024-02-02&interval=1d")
    )
    r2 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2026-01-02&end=2026-02-02&interval=1d")
    )
    spanning = client.get(
        section_url(section, f"chart/{stock.pk}?start=2024-01-02&end=2026-02-02&interval=1d")
    )
    assert r1.status_code == r2.status_code == spanning.status_code == 200
    assert len(calls) == 3
    # Spanning response must include interior 2025 dates, not omit them
    assert any(p["date"].startswith("2025-") for p in spanning.json()["data"])

    # Repro 2: old slice near 1y start + fresh 1m slice -> 1y MUST miss, not serve a 10m hole
    stock2 = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-SPAN-2", ticker="SPAN2.DE", currency="EUR"
    )
    today = timezone.localdate()
    one_year_ago = today - timedelta(days=365)
    old_end = one_year_ago + timedelta(days=20)
    calls.clear()
    a1 = client.get(
        section_url(
            section,
            f"chart/{stock2.pk}?start={one_year_ago.isoformat()}&end={old_end.isoformat()}&interval=1d",
        )
    )
    a2 = client.get(section_url(section, f"chart/{stock2.pk}?range=1m&interval=1d"))
    a3 = client.get(section_url(section, f"chart/{stock2.pk}?range=1y&interval=1d"))
    assert a1.status_code == a2.status_code == a3.status_code == 200
    assert len(calls) == 3
    assert len(a3.json()["data"]) > 200


def test_short_adjacent_custom_range_and_future_end_do_not_produce_false_hits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("chart-bounds-edge")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-EDGE-1", ticker="EDGE.DE", currency="EUR"
    )
    calls: list[tuple[str | None, str | None]] = []

    def fake_chart(
        _ticker: str,
        *,
        start: str | None = None,
        end: str | None = None,
        **_kwargs: Any,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        calls.append((start, end))
        assert start is not None and end is not None
        today = timezone.localdate()
        clamped = min(date.fromisoformat(end), today)
        days = _trading_days_between(date.fromisoformat(start), clamped)
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": d.isoformat(),
                    "precio": 50.0,
                    "open": 50.0,
                    "high": 50.0,
                    "low": 50.0,
                    "close": 50.0,
                }
                for d in days
            ],
        )

    monkeypatch.setattr(market_views, "yahoo_chart", fake_chart)

    # 1. Seed Jan 2..Jan 10, then request adjacent short range Jan 12..Jan 16 (<=10d)
    section = section_for(ws, "stocks_etfs")
    r1 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2025-01-02&end=2025-01-10&interval=1d")
    )
    r2 = client.get(
        section_url(section, f"chart/{stock.pk}?start=2025-01-12&end=2025-01-16&interval=1d")
    )
    assert r1.status_code == r2.status_code == 200
    assert len(calls) == 2
    assert len(r2.json()["data"]) >= 4

    # 2. Request with future end date must clamp coverage to today (not poison future dates)
    stock2 = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-EDGE-2", ticker="EDGE2.DE", currency="EUR"
    )
    calls.clear()
    monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 7, 1))
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 7, 1, 12, 0, tzinfo=UTC))
    f1 = client.get(
        section_url(section, f"chart/{stock2.pk}?start=2026-06-01&end=2026-12-31&interval=1d")
    )
    assert f1.status_code == 200
    assert len(calls) == 1

    # Advance "today" to 2026-07-31 and request 2026-06-01..2026-07-30 -> must NOT return stale data
    monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 7, 31))
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 7, 31, 12, 0, tzinfo=UTC))
    f2 = client.get(
        section_url(section, f"chart/{stock2.pk}?start=2026-06-01&end=2026-07-30&interval=1d")
    )
    assert f2.status_code == 200
    assert len(calls) == 2
    assert f2.json()["data"][-1]["date"] == "2026-07-30"


def test_rates_to_base_handles_gbp_gbx_identity_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("GBp/GBP conversion must not call Yahoo")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    dates = [date(2026, 6, 1), date(2026, 6, 2)]

    gbx_to_gbp = fx.rates_to_base("GBp", "GBP", dates)
    gbp_to_gbx = fx.rates_to_base("GBP", "GBp", dates)

    assert all(
        conv.rate == Decimal("0.01") and conv.source == "identity" for conv in gbx_to_gbp.values()
    )
    assert all(
        conv.rate == Decimal("100") and conv.source == "identity" for conv in gbp_to_gbx.values()
    )


def test_batch_chart_upsert_deduplicates_duplicate_instruments() -> None:
    history.clear_memory_caches()
    ws, _client = _workspace_client("chart-dup-inst")
    stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-DUP-1", ticker="DUP.DE", currency="EUR"
    )
    today = timezone.localdate()
    days = _trading_days_between(today - timedelta(days=10), today)

    def fake_chart(*_args: Any, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return (
            {"currency": "EUR"},
            [
                {
                    "fecha": d.isoformat(),
                    "precio": 75.0,
                    "open": 74.0,
                    "high": 76.0,
                    "low": 73.0,
                    "close": 75.0,
                }
                for d in days
            ],
        )

    # Two asset keys referencing the exact same Instrument must not cause CardinalityViolation
    result = history.get_batch_instrument_charts(
        {"ALIAS_A": (stock, "DUP.DE"), "ALIAS_B": (stock, "DUP.DE")},
        range_name="1m",
        interval="1d",
        start=days[0].isoformat(),
        end=days[-1].isoformat(),
        fetch_chart=fake_chart,
    )
    assert set(result) == {"ALIAS_A", "ALIAS_B"}
    assert MarketPrice.objects.filter(
        instrument=stock, granularity=MarketPrice.Granularity.DAY, source="yahoo"
    ).count() == len(days)


def test_performance_fx_group_fallback_isolates_single_asset_conversion_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("perf-fx-isolation")
    account = Account.objects.create(
        workspace=ws, name="Stocks", kind=Account.Kind.STOCKS, currency="EUR"
    )
    good = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-GOOD", ticker="GOOD.US", currency="USD"
    )
    bad = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-BAD", ticker="BAD.US", currency="USD"
    )
    for inst in (good, bad):
        Transaction.objects.create(
            account=account,
            instrument=inst,
            trade_date=date(2026, 6, 1),
            operation_type=Transaction.OperationType.BUY,
            quantity=Decimal("1"),
            unit_price=Decimal("100"),
            net_amount=Decimal("100"),
            base_net_amount=Decimal("90"),
            currency="USD",
            base_currency="EUR",
        )

    def fake_chart(ticker: str, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if ticker == "GOOD.US":
            return {"currency": "USD"}, [{"fecha": "2026-06-01", "precio": 100.0}]
        # Outlier date that fails FX conversion
        return {"currency": "USD"}, [{"fecha": "2026-06-02", "precio": 200.0}]

    def selective_rates(
        _quote: str, _base: str, dates: list[date], **_kwargs: Any
    ) -> dict[date, fx.FxConversion]:
        if date(2026, 6, 2) in dates:
            raise fx.CurrencyConversionError("missing FX on 2026-06-02")
        return {d: fx.FxConversion(Decimal("0.9"), d, "test") for d in dates}

    monkeypatch.setattr(performance_views, "yahoo_chart", fake_chart)
    monkeypatch.setattr(performance_views, "rates_to_base", selective_rates)

    section = section_for(ws, "stocks_etfs")
    resp = client.get(section_url(section, "performance?start=2026-06-01&end=2026-06-05"))
    assert resp.status_code == 200
    # GOOD.US must still be valued even though BAD.US failed FX conversion
    assert resp.json()["data"] == [
        {"date": "2026-06-01", "value": 90.0, "invested": 90.0, "pnl": 0.0, "pnl_percent": 0.0}
    ]

    # The reference report counts both cash flows when only one asset can be valued.
    reference = performance_queries.investment_performance_report(
        ws,
        "stock",
        period=performance_queries.PerformancePeriod("custom", date(2026, 6, 1), date(2026, 6, 5)),
        dependencies=performance_views.performance_dependencies(),
    )
    assert reference["data"] == [
        {
            "date": "2026-06-01",
            "value": 90.0,
            "invested": 180.0,
            "pnl": -90.0,
            "pnl_percent": -50.0,
        }
    ]


def test_yahoo_get_handles_invalid_json_and_truncated_gzip_without_leaking_or_corrupting_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yahoo._close_pooled_connections()
    created: list[Any] = []
    responses: list[tuple[bytes, str]] = [
        (b"{not-valid-json", ""),
        (gzip.compress(b'{"ok": true}')[:10], "gzip"),  # truncated gzip -> EOFError / incomplete
        (b"not-even-gzip", "gzip"),  # invalid gzip -> zlib.error
        (b'{"ok": true}', ""),  # healthy follow-up must succeed on a fresh socket
    ]

    class FakeResp:
        def __init__(self, body: bytes, encoding: str) -> None:
            self._body = body
            self._encoding = encoding
            self.status = 200
            self.will_close = False

        def read(self, _amt: int | None = None) -> bytes:
            return self._body

        def getheader(self, name: str, default: str | None = None) -> str | None:
            if name.lower() == "content-encoding":
                return self._encoding
            if name.lower() == "connection":
                return "keep-alive"
            return default

    class FakeConn:
        def __init__(self, host: str, timeout: int, context: Any) -> None:
            self.host = host
            self.sock = object()
            self.closed = False
            created.append(self)

        def request(self, *_args: Any, **_kwargs: Any) -> None:
            pass

        def getresponse(self) -> FakeResp:
            body, enc = responses.pop(0)
            return FakeResp(body, enc)

        def close(self) -> None:
            self.closed = True
            self.sock = None

    monkeypatch.setattr(http.client, "HTTPSConnection", FakeConn)
    try:
        for _ in range(3):
            with pytest.raises(MarketDataError):
                yahoo._get("query1.finance.yahoo.com", "/v8/finance/chart/TEST", {"range": "1y"})
        # All 3 failing connections must be closed and NOT left in the pool
        assert len(created) == 3
        assert all(conn.closed for conn in created)

        # Follow-up succeeds on a clean connection
        ok = yahoo._get("query1.finance.yahoo.com", "/v8/finance/chart/TEST", {"range": "1y"})
        assert ok == {"ok": True}
        assert len(created) == 4
        assert not created[3].closed
    finally:
        yahoo._close_pooled_connections()


# ---------------------------------------------------------------------------
# 7. Phase 3: Zero-holding asset pruning & fully-closed portfolio fallback
# ---------------------------------------------------------------------------


def test_performance_skips_yahoo_for_pre_window_closed_assets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("perf-prune-closed")
    account = Account.objects.create(
        workspace=ws, name="Stocks", kind=Account.Kind.STOCKS, currency="EUR"
    )
    active_stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-ACT", ticker="ACT.DE", currency="EUR"
    )
    closed_stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-OLD", ticker="OLD.DE", currency="EUR"
    )

    # OLD.DE bought for 100 and fully sold for 140 (+40 realized PnL) BEFORE window 2026-01-01
    Transaction.objects.create(
        account=account,
        instrument=closed_stock,
        trade_date=date(2024, 1, 10),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("10"),
        unit_price=Decimal("10"),
        net_amount=Decimal("100"),
        base_net_amount=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
    )
    Transaction.objects.create(
        account=account,
        instrument=closed_stock,
        trade_date=date(2024, 6, 10),
        operation_type=Transaction.OperationType.SELL,
        quantity=Decimal("10"),
        unit_price=Decimal("14"),
        net_amount=Decimal("140"),
        base_net_amount=Decimal("140"),
        currency="EUR",
        base_currency="EUR",
    )
    # ACT.DE bought for 200 and still held in 2026
    Transaction.objects.create(
        account=account,
        instrument=active_stock,
        trade_date=date(2025, 12, 1),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("2"),
        unit_price=Decimal("100"),
        net_amount=Decimal("200"),
        base_net_amount=Decimal("200"),
        currency="EUR",
        base_currency="EUR",
    )

    fetched_tickers: list[str] = []

    def fake_chart(ticker: str, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        fetched_tickers.append(ticker)
        return (
            {"currency": "EUR"},
            [{"fecha": "2026-06-01", "precio": 110.0, "close": 110.0}],
        )

    monkeypatch.setattr(performance_views, "yahoo_chart", fake_chart)

    section = section_for(ws, "stocks_etfs")
    resp = client.get(section_url(section, "performance?start=2026-01-01&end=2026-06-30"))
    assert resp.status_code == 200
    # Only ACT.DE is fetched; pre-window closed OLD.DE is skipped!
    assert fetched_tickers == ["ACT.DE"]
    assert resp.json()["data"] == [
        {"date": "2026-06-01", "value": 220.0, "invested": 200.0, "pnl": 20.0, "pnl_percent": 10.0}
    ]

    # The reference report retains realized P&L on positions closed before coverage.
    reference = performance_queries.investment_performance_report(
        ws,
        "stock",
        period=performance_queries.PerformancePeriod("custom", date(2026, 1, 1), date(2026, 6, 30)),
        dependencies=performance_views.performance_dependencies(),
    )
    assert fetched_tickers == ["ACT.DE"]
    # Value = 2 * 110 = 220; Contributions = 300; Withdrawals = 140
    # Invested = max(0, 300 - 140) = 160; PnL = 220 + 140 - 300 = +60 (20 unrealized + 40 realized)
    assert reference["data"] == [
        {
            "date": "2026-06-01",
            "value": 220.0,
            "invested": 160.0,
            "pnl": 60.0,
            "pnl_percent": 20.0,
        }
    ]


def test_performance_falls_back_to_closed_assets_when_portfolio_is_fully_liquidated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("perf-all-closed")
    account = Account.objects.create(
        workspace=ws, name="Stocks", kind=Account.Kind.STOCKS, currency="EUR"
    )
    closed_stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-LIQ", ticker="LIQ.DE", currency="EUR"
    )
    Transaction.objects.create(
        account=account,
        instrument=closed_stock,
        trade_date=date(2024, 1, 10),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("10"),
        unit_price=Decimal("10"),
        net_amount=Decimal("100"),
        base_net_amount=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
    )
    Transaction.objects.create(
        account=account,
        instrument=closed_stock,
        trade_date=date(2024, 6, 10),
        operation_type=Transaction.OperationType.SELL,
        quantity=Decimal("10"),
        unit_price=Decimal("15"),
        net_amount=Decimal("150"),
        base_net_amount=Decimal("150"),
        currency="EUR",
        base_currency="EUR",
    )

    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: (
            {"currency": "EUR"},
            [{"fecha": "2026-06-01", "precio": 15.0, "close": 15.0}],
        ),
    )

    section = section_for(ws, "stocks_etfs")
    resp = client.get(section_url(section, "performance?start=2026-01-01&end=2026-06-30"))
    assert resp.status_code == 200
    assert resp.json()["data"] == [
        {
            "date": "2026-06-01",
            "value": 0.0,
            "invested": 0.0,
            "pnl": 50.0,
            "pnl_percent": 50.0,
        }
    ]


def test_performance_falls_back_to_closed_assets_when_active_assets_fail_or_lack_ticker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history.clear_memory_caches()
    ws, client = _workspace_client("perf-active-fail-fallback")
    account = Account.objects.create(
        workspace=ws, name="Stocks", kind=Account.Kind.STOCKS, currency="EUR"
    )
    closed_stock = _create_instrument(
        ws, kind=Instrument.Kind.STOCK, identity="SYNTH-CLS-FB", ticker="CLSFB.DE", currency="EUR"
    )
    failing_active = _create_instrument(
        ws,
        kind=Instrument.Kind.STOCK,
        identity="SYNTH-ACT-FAIL",
        ticker="ACTFAIL.DE",
        currency="EUR",
    )
    # Closed stock with +50 realized PnL before window
    Transaction.objects.create(
        account=account,
        instrument=closed_stock,
        trade_date=date(2024, 1, 10),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("10"),
        unit_price=Decimal("10"),
        net_amount=Decimal("100"),
        base_net_amount=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
    )
    Transaction.objects.create(
        account=account,
        instrument=closed_stock,
        trade_date=date(2024, 6, 10),
        operation_type=Transaction.OperationType.SELL,
        quantity=Decimal("10"),
        unit_price=Decimal("15"),
        net_amount=Decimal("150"),
        base_net_amount=Decimal("150"),
        currency="EUR",
        base_currency="EUR",
    )
    # Active stock whose Yahoo ticker fails with MarketDataError
    Transaction.objects.create(
        account=account,
        instrument=failing_active,
        trade_date=date(2025, 12, 1),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("1"),
        unit_price=Decimal("50"),
        net_amount=Decimal("50"),
        base_net_amount=Decimal("50"),
        currency="EUR",
        base_currency="EUR",
    )

    fetched: list[str] = []

    def chart_with_active_failure(
        ticker: str, **_kwargs: Any
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        fetched.append(ticker)
        if ticker == "ACTFAIL.DE":
            raise MarketDataError("delisted active ticker")
        return (
            {"currency": "EUR"},
            [{"fecha": "2026-06-01", "precio": 15.0, "close": 15.0}],
        )

    monkeypatch.setattr(performance_views, "yahoo_chart", chart_with_active_failure)

    # Case A: active asset has a ticker, but Yahoo fails -> falls back to closed asset
    section = section_for(ws, "stocks_etfs")
    resp_a = client.get(section_url(section, "performance?start=2026-01-01&end=2026-06-30"))
    assert resp_a.status_code == 200
    assert fetched == ["ACTFAIL.DE", "CLSFB.DE"]
    # Contributions = 150, Withdrawals = 150, Value = 0 (active unpriced, closed 0 qty) -> PnL = 0
    assert len(resp_a.json()["data"]) == 1
    assert resp_a.json()["data"][0]["date"] == "2026-06-01"

    # Case B: active asset lacks a Yahoo ticker altogether -> falls back to closed asset
    InstrumentIdentifier.objects.filter(
        instrument=failing_active, scheme=InstrumentIdentifier.Scheme.YAHOO
    ).delete()
    monkeypatch.setattr(
        performance_views,
        "yahoo_ticker",
        lambda inst: (
            "CLSFB.DE"
            if inst.pk == closed_stock.pk
            else (_ for _ in ()).throw(MarketDataError("no ticker"))
        ),
    )
    fetched.clear()
    history.clear_memory_caches()
    MarketPrice.objects.filter(instrument=closed_stock).delete()
    resp_b = client.get(section_url(section, "performance?start=2026-01-01&end=2026-06-30"))
    assert resp_b.status_code == 200
    assert fetched == ["CLSFB.DE"]
    assert len(resp_b.json()["data"]) == 1
