"""HTTP regression tests for latest SPOT market-price selection and materialization."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from apps.market_data import fx, yahoo
from apps.market_data.models import (
    FxRate,
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceInstrument,
    WorkspaceMarketPriceOverride,
)
from apps.users.models import User
from apps.workspaces.models import Workspace
from django.db.models.signals import post_init
from rest_framework.test import APIClient

from tests.section_helpers import section_for, section_url

pytestmark = pytest.mark.django_db

BASE_AT = datetime(2026, 3, 15, 12, 0, tzinfo=UTC)
DAY, MIN = timedelta(days=1), timedelta(minutes=1)
KINDS = (Instrument.Kind.FUND, Instrument.Kind.STOCK, Instrument.Kind.CRYPTO)
KIND_TEMPLATES = {
    Instrument.Kind.FUND: "funds",
    Instrument.Kind.STOCK: "stocks_etfs",
    Instrument.Kind.CRYPTO: "crypto",
}
G = MarketPrice.Granularity
NON_SPOT = (G.DAY, G.WEEK, G.MONTH)
MarketPriceTracker = Callable[[], AbstractContextManager[list[MarketPrice]]]


@pytest.fixture(autouse=True)
def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected market-data network call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    monkeypatch.setattr(yahoo, "quote_price", fail)
    monkeypatch.setattr(yahoo, "chart", fail)
    monkeypatch.setattr(yahoo, "search", fail)


@pytest.fixture
def track_market_prices() -> MarketPriceTracker:
    """Capture MarketPrice post_init materializations with guaranteed disconnect."""

    @contextmanager
    def _track() -> Iterator[list[MarketPrice]]:
        seen: list[MarketPrice] = []
        uid = f"latest-market-prices-{uuid4()}"

        def _record(sender: Any, instance: MarketPrice, **_: Any) -> None:
            seen.append(instance)

        post_init.connect(_record, sender=MarketPrice, weak=False, dispatch_uid=uid)
        try:
            yield seen
        finally:
            post_init.disconnect(sender=MarketPrice, dispatch_uid=uid)

    return _track


def _get_tracked(
    client: APIClient, endpoint: str, track: MarketPriceTracker, allowed_ids: set[UUID]
) -> Any:
    with track() as materialized:
        response = client.get(endpoint)
    assert response.status_code == 200
    assert all(p.granularity == G.SPOT for p in materialized)
    counts = Counter(p.instrument_id for p in materialized)
    assert set(counts) <= allowed_ids
    assert all(count <= 1 for count in counts.values()), dict(counts)
    return response.json()


def _instrument(ws: Workspace, kind: str, tag: str, currency: str = "EUR") -> Instrument:
    inst = Instrument.objects.create(kind=kind, name=f"Synth {kind} {tag}", quote_currency=currency)
    schemes = InstrumentIdentifier.Scheme
    scheme = schemes.CRYPTO_SYMBOL if kind == Instrument.Kind.CRYPTO else schemes.ISIN
    val = f"SYNTH-{kind.upper()}-{tag.upper()}"
    InstrumentIdentifier.objects.create(instrument=inst, scheme=scheme, value=val, is_primary=True)
    WorkspaceInstrument.objects.create(workspace=ws, instrument=inst)
    return inst


def _mp(
    inst: Instrument, at: datetime, close: Decimal, gran: str, cur: str, src: str
) -> MarketPrice:
    return MarketPrice(
        instrument=inst, quoted_at=at, granularity=gran, close=close, currency=cur, source=src
    )


def _spot(
    inst: Instrument, at: datetime, close: str, *, source: str, created_min: int
) -> MarketPrice:
    price = _mp(inst, at, Decimal(close), G.SPOT, "EUR", source)
    price.save()
    MarketPrice.objects.filter(pk=price.pk).update(created_at=BASE_AT + created_min * MIN)
    return price


def _seed_quotes(
    inst: Instrument,
    at: datetime,
    close: str | None = None,
    cur: str = "EUR",
    non_spot: bool = False,
) -> None:
    rows: list[MarketPrice] = []
    if close is not None:
        base = Decimal(close)
        rows += [_mp(inst, at - i * DAY, base + i, G.SPOT, cur, "hist") for i in range(10)]
    if non_spot:
        hi = Decimal(900)
        rows += [_mp(inst, at + i * DAY, hi + i, g, "EUR", g) for i, g in enumerate(NON_SPOT, 1)]
    MarketPrice.objects.bulk_create(rows)


def _override(
    ws: Workspace, inst: Instrument, at: datetime, close: str, currency: str = "EUR"
) -> WorkspaceMarketPriceOverride:
    defaults = {"quoted_at": at, "close": Decimal(close), "currency": currency, "source": "manual"}
    ov, _ = WorkspaceMarketPriceOverride.objects.update_or_create(
        workspace=ws, instrument=inst, defaults=defaults
    )
    return ov


def _seed_usd_fx() -> None:
    FxRate.objects.create(
        quote_currency="USD",
        base_currency="EUR",
        rate_date=BASE_AT.date(),
        rate=Decimal("0.8"),
        source="synthetic-fx",
    )


@pytest.mark.parametrize("kind", KINDS)
def test_price_endpoints_select_latest_spot_overrides_and_fx(
    traded_context: tuple[APIClient, User],
    track_market_prices: MarketPriceTracker,
    kind: Instrument.Kind,
) -> None:
    """Enforce visibility, kind filtering, ordering, ties, overrides, offline FX, and <=1 read."""
    client, user = traded_context
    ws = user.memberships.get().workspace
    section = section_for(ws, KIND_TEMPLATES[kind])
    foreign_ws = Workspace.objects.create(
        name="Foreign", slug=f"foreign-{kind}", base_currency="EUR"
    )
    endpoint = section_url(section, "prices")
    _seed_usd_fx()

    # Seeded visible instrument: history, non-SPOT, quoted_at > created_at, tie, older/foreign ov.
    seeded = Instrument.objects.get(kind=kind)
    _seed_quotes(seeded, BASE_AT - 2 * DAY, "180", non_spot=True)
    _spot(seeded, BASE_AT - DAY, "999", source="provider-d", created_min=10)
    winner = _spot(seeded, BASE_AT, "199.5", source="provider-a", created_min=3)
    loser = _spot(seeded, BASE_AT, "150", source="provider-z", created_min=2)
    _override(ws, seeded, BASE_AT - DAY, "111")
    _override(foreign_ws, seeded, BASE_AT + 3 * DAY, "999")

    # Equal-timestamp USD override (offline FX), later override, and providerless override.
    equal_inst = _instrument(ws, kind, "eq", currency="USD")
    _seed_quotes(equal_inst, BASE_AT, "88", "USD")
    equal_ov = _override(ws, equal_inst, BASE_AT, "100", currency="USD")
    later_inst = _instrument(ws, kind, "later")
    _seed_quotes(later_inst, BASE_AT, "60")
    later_ov = _override(ws, later_inst, BASE_AT + 2 * DAY, "72.5")
    only_inst = _instrument(ws, kind, "only")
    _seed_quotes(only_inst, BASE_AT, non_spot=True)
    only_ov = _override(ws, only_inst, BASE_AT, "42.5")

    # Excluded: quoteless, non-SPOT-only, hidden foreign instrument (plus other kinds from fixture).
    _instrument(ws, kind, "empty")
    _seed_quotes(_instrument(ws, kind, "day"), BASE_AT, non_spot=True)
    hidden = _instrument(foreign_ws, kind, "hid")
    _seed_quotes(hidden, BASE_AT, "500")
    _override(foreign_ws, hidden, BASE_AT + 5 * DAY, "777")

    provider_ids = {seeded.pk, equal_inst.pk, later_inst.pk}
    rows = _get_tracked(client, endpoint, track_market_prices, provider_ids)
    ids = [r["instrument_id"] for r in rows]
    assert ids == [*map(str, sorted(provider_ids)), str(only_inst.pk)]
    by_id = {r["instrument_id"]: r for r in rows}
    assert {k: (r["id"], r["close"], r["source"]) for k, r in by_id.items()} == {
        str(seeded.pk): (str(winner.pk), 199.5, "provider-a"),
        str(equal_inst.pk): (str(equal_ov.pk), 100.0, "manual"),
        str(later_inst.pk): (str(later_ov.pk), 72.5, "manual"),
        str(only_inst.pk): (str(only_ov.pk), 42.5, "manual"),
    }
    eq = by_id[str(equal_inst.pk)]
    assert eq["currency"] == "USD" and eq["base_currency"] == "EUR"
    assert (eq["fx_rate_to_base"], eq["base_close"], eq["fx_source"]) == (0.8, 80.0, "synthetic-fx")

    # Flipping created_at on tied quoted_at rows proves created_at breaks ties deterministically.
    MarketPrice.objects.filter(pk=loser.pk).update(created_at=BASE_AT + 11 * MIN)
    flipped = _get_tracked(client, endpoint, track_market_prices, provider_ids)
    row = next(r for r in flipped if r["instrument_id"] == str(seeded.pk))
    assert (row["id"], row["close"], row["source"]) == (str(loser.pk), 150.0, "provider-z")


def test_price_endpoint_empty_without_spot_and_tracker_disconnects(
    traded_context: tuple[APIClient, User], track_market_prices: MarketPriceTracker
) -> None:
    """Return empty with 0 reads when a kind lacks SPOT/overrides and guarantee signal cleanup."""
    client, user = traded_context
    ws = user.memberships.get().workspace
    section = section_for(ws, "stocks_etfs")
    stock = Instrument.objects.get(kind=Instrument.Kind.STOCK)
    MarketPrice.objects.filter(instrument=stock).delete()
    _seed_quotes(stock, BASE_AT, non_spot=True)
    _instrument(ws, Instrument.Kind.STOCK, "empty")

    with track_market_prices() as normal_mat:
        response = client.get(section_url(section, "prices"))
    assert response.status_code == 200 and response.json() == [] and normal_mat == []

    def _raise_synthetic_failure() -> None:
        raise RuntimeError("synthetic failure")

    with pytest.raises(RuntimeError), track_market_prices() as failed_mat:
        _raise_synthetic_failure()
    assert MarketPrice.objects.first() is not None and normal_mat == [] and failed_mat == []


@pytest.mark.parametrize("kind", KINDS)
def test_analysis_endpoints_use_latest_spot_overrides_and_fx(
    traded_context: tuple[APIClient, User],
    track_market_prices: MarketPriceTracker,
    kind: Instrument.Kind,
) -> None:
    """All three analysis endpoints honor latest SPOT, overrides, offline FX, and <=1 SPOT read."""
    client, user = traded_context
    ws = user.memberships.get().workspace
    section = section_for(ws, KIND_TEMPLATES[kind])
    inst = Instrument.objects.get(kind=kind)
    _seed_usd_fx()
    _seed_quotes(inst, BASE_AT, "150", "USD", non_spot=True)

    for offset_days, close, currency, expected in (
        (-1, "80", "EUR", 120.0),  # Older override loses to latest USD SPOT (150 * 0.8).
        (0, "165", "EUR", 165.0),  # Equal-timestamp override wins.
        (1, "200", "USD", 160.0),  # Later USD override wins and converts offline (200 * 0.8).
    ):
        _override(ws, inst, BASE_AT + offset_days * DAY, close, currency)
        payload = _get_tracked(
            client, section_url(section, "analysis"), track_market_prices, {inst.pk}
        )
        pos = next(r for r in payload["positions"] if r["instrument_id"] == str(inst.pk))
        assert pos["current_price"] == expected
