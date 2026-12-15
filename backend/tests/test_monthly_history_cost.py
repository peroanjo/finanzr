"""Regression tests for incremental monthly position accumulation in Overview."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from copy import copy
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from apps.accounts.models import Account
from apps.common.models import SummaryPreference
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceInstrument,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from rest_framework.test import APIClient

from finanzr.domain.positions import PositionAccumulator

from .measure_history import _seed_control


def _get_overview_with_apply_counts(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[dict[str, Any], Counter[str]]:
    counts: Counter[str] = Counter()
    original_apply = PositionAccumulator.apply

    def count_apply(self: PositionAccumulator, order: Mapping[str, Any]) -> None:
        asset_id = str(order.get("isin") or order.get("symbol") or "")
        counts[asset_id] += 1
        original_apply(self, order)

    with monkeypatch.context() as mp:
        mp.setattr(PositionAccumulator, "apply", count_apply)
        response = client.get("/api/overview")
    assert response.status_code == 200, response.content[:300]
    payload = response.json()
    assert isinstance(payload, dict)
    return payload, counts


@pytest.mark.django_db
def test_overview_applies_each_order_once_without_splits(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Overview applies each stock buy once across 120 split-free months."""
    client, user = traded_context
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(user=user, workspace=workspace, included_sources=["stocks"])
    _seed_control(1, 120, 600, False, include_splits=False)

    payload, counts = _get_overview_with_apply_counts(client, monkeypatch)

    history = payload["history"]
    assert len(history) == 120
    by_month = {row["fecha"]: row["total"] for row in history}
    assert by_month["2017-01"] == pytest.approx(500.0)
    assert by_month["2025-12"] == pytest.approx(54000.0)
    assert by_month["2026-01"] == pytest.approx(59950.0)
    assert by_month["2026-12"] == pytest.approx(66000.0)
    assert payload["summary"]["net_worth"] == pytest.approx(66000.0)

    assert counts.total() == 600
    assert counts["SYNTH-STOCK-001"] == 600


@pytest.mark.django_db
def test_split_replays_only_affected_instrument(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stock split on one instrument must not replay orders of unrelated stocks."""
    client, user = traded_context
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(user=user, workspace=workspace, included_sources=["stocks"])

    template_tx = Transaction.objects.get(account__kind=Account.Kind.STOCKS)
    split_stock = template_tx.instrument
    other_stock = Instrument.objects.create(
        kind=Instrument.Kind.STOCK,
        name="Synthetic Unsplit Stock",
        quote_currency="EUR",
    )
    InstrumentIdentifier.objects.create(
        instrument=other_stock,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value="SYNTH-STOCK-002",
        venue="",
        is_primary=True,
    )
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=other_stock)
    MarketPrice.objects.create(
        instrument=other_stock,
        quoted_at=datetime(2026, 1, 31, 12, tzinfo=UTC),
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("40"),
        currency="EUR",
        source="synthetic-fixture",
    )

    Transaction.objects.all().delete()
    trade_dates = (
        date(2024, 10, 1),
        date(2024, 11, 1),
        date(2024, 12, 1),
        date(2025, 2, 1),
        date(2026, 1, 1),
    )
    rows: list[Transaction] = []
    for index, trade_date in enumerate(trade_dates):
        split_tx = copy(template_tx)
        split_tx.pk = UUID(int=2000 + index)
        split_tx.instrument = split_stock
        split_tx.external_id = f"split-stock-{index}"
        split_tx.trade_date = split_tx.settlement_date = trade_date
        rows.append(split_tx)

        other_tx = copy(template_tx)
        other_tx.pk = UUID(int=3000 + index)
        other_tx.instrument = other_stock
        other_tx.external_id = f"other-stock-{index}"
        other_tx.trade_date = other_tx.settlement_date = trade_date
        other_tx.quantity = Decimal("1")
        other_tx.unit_price = other_tx.base_unit_price = Decimal("30")
        other_tx.net_amount = other_tx.base_net_amount = Decimal("30")
        other_tx.raw_metadata = {"legacy_name": "Synthetic Unsplit Stock"}
        rows.append(other_tx)
    Transaction.objects.bulk_create(rows)

    payload, counts = _get_overview_with_apply_counts(client, monkeypatch)

    by_month = {row["fecha"]: row["total"] for row in payload["history"]}
    assert by_month["2024-12"] == pytest.approx(390.0)
    assert by_month["2025-02"] == pytest.approx(520.0)
    assert by_month["2026-01"] == pytest.approx(1080.0)
    assert payload["summary"]["net_worth"] == pytest.approx(1080.0)

    assert counts["SYNTH-STOCK-002"] == len(trade_dates)
    # At most the three purchases before the split need replaying.
    assert len(trade_dates) <= counts["SYNTH-STOCK-001"] <= len(trade_dates) + 3
