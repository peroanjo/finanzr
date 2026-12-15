"""Offline characterization tests for monthly traded history on GET /api/overview."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from apps.common.models import SummaryPreference
from apps.market_data import fx, yahoo
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    StockSplit,
    WorkspaceInstrument,
    WorkspaceMarketPriceOverride,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

Op = Transaction.OperationType
Flow = Transaction.CashFlowType


@pytest.fixture(autouse=True)
def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected market-data network call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    for attr in ("quote_price", "chart", "search"):
        monkeypatch.setattr(yahoo, attr, fail)


def _tx(
    tpl: Transaction,
    trade: str,
    qty: str,
    price: str,
    *,
    op: str | None = None,
    flow: str | None = None,
    settled: str | None = None,
    inst: Instrument | None = None,
    saveback: bool = False,
    hour: int | None = None,
) -> Transaction:
    tx = copy.copy(tpl)
    trade_dt = date.fromisoformat(trade)
    settled_dt = None if settled is None else date.fromisoformat(settled)
    q, p = Decimal(qty), Decimal(price)
    tx.pk, tx.external_id = uuid.uuid4(), f"synth:{uuid.uuid4().hex[:10]}"
    tx.trade_date, tx.settlement_date = trade_dt, settled_dt
    tx.quantity, tx.unit_price, tx.base_unit_price = q, p, p
    tx.net_amount = tx.base_net_amount = q * p
    tx.fx_rate_date, tx.is_saveback = settled_dt or trade_dt, saveback
    if op is not None:
        tx.operation_type = op
    if flow is not None:
        tx.cash_flow_type = flow
    if inst is not None:
        tx.instrument, tx.raw_metadata = inst, {"legacy_name": inst.name}
    tx.save(force_insert=True)
    if hour is not None:
        ts = datetime(trade_dt.year, trade_dt.month, trade_dt.day, hour, tzinfo=UTC)
        Transaction.objects.filter(pk=tx.pk).update(created_at=ts)
    return tx


def _quote(inst: Instrument, day: str, close: str, *, ws: Workspace | None = None) -> None:
    dt = date.fromisoformat(day)
    quoted_at = datetime(dt.year, dt.month, dt.day, 12, tzinfo=UTC)
    if ws is None:
        MarketPrice.objects.create(
            instrument=inst,
            quoted_at=quoted_at,
            granularity=MarketPrice.Granularity.SPOT,
            close=Decimal(close),
            currency="EUR",
            source="synthetic-test",
        )
    else:
        WorkspaceMarketPriceOverride.objects.create(
            workspace=ws,
            instrument=inst,
            quoted_at=quoted_at,
            close=Decimal(close),
            currency="EUR",
            source="manual",
        )


def _assert_series(
    client: APIClient, user: User, key: str, expected: list[tuple[str, float, float]]
) -> None:
    ws = user.memberships.get().workspace
    SummaryPreference.objects.create(user=user, workspace=ws, included_sources=[key])
    response = client.get("/api/overview")
    assert response.status_code == 200
    payload = response.json()
    history = payload["history"]
    assert [row["fecha"] for row in history] == [row[0] for row in expected]
    for row, (_, exp_val, exp_contrib) in zip(history, expected, strict=True):
        assert row["source_totals"][key] == pytest.approx(exp_val)
        assert row["source_contributions"][key] == pytest.approx(exp_contrib)
        assert row["total"] == pytest.approx(exp_val)
        assert row["inv_aportes"] == pytest.approx(exp_contrib)
    assert payload["summary"]["net_worth"] == pytest.approx(expected[-1][1])


def test_monthly_stocks_history_characterization(traded_context: tuple[APIClient, User]) -> None:
    """Characterize stock sales, reopening, manual override, splits, and unquoted cost."""
    client, user = traded_context
    ws = user.memberships.get().workspace
    tpl = Transaction.objects.select_related("account", "instrument").get(
        external_id="SYNTH-STOCK-BUY-001"
    )
    stock = tpl.instrument
    # Unquoted Dec 2024 falls back to proportional cost; seeded 2025-01-01 2:1 split follows.
    _tx(tpl, "2024-12-10", "2", "40")
    _tx(tpl, "2024-12-20", "1", "50", op=Op.SELL)
    # Full close in Feb; reopen in Mar around a 2:1 split (same-day buy unaffected) + override.
    _tx(tpl, "2026-02-10", "4", "60", op=Op.SELL)
    _tx(tpl, "2026-03-05", "3", "30")
    StockSplit.objects.create(
        workspace=ws, instrument=stock, effective_date=date(2026, 3, 10), ratio=Decimal("2")
    )
    _tx(tpl, "2026-03-10", "1", "20")
    _tx(tpl, "2026-03-20", "1", "25", op=Op.SELL)
    _quote(stock, "2026-03-20", "22")
    _quote(stock, "2026-03-20", "30", ws=ws)
    # Gap month with no transactions: successive 3:1 split scales prior holdings.
    StockSplit.objects.create(
        workspace=ws, instrument=stock, effective_date=date(2026, 4, 15), ratio=Decimal("3")
    )
    _quote(stock, "2026-04-30", "12")
    _assert_series(
        client,
        user,
        "stocks",
        [
            ("2024-12", 40.0, 30.0),
            ("2026-01", 220.0, 100.0),
            ("2026-02", 0.0, -240.0),
            ("2026-03", 180.0, 85.0),
            ("2026-04", 216.0, 0.0),
        ],
    )


def test_monthly_crypto_history_characterization(traded_context: tuple[APIClient, User]) -> None:
    """Characterize same-day ordering, oversell-to-reopen carryover, and saveback."""
    client, user = traded_context
    tpl = Transaction.objects.select_related("account", "instrument").get(
        external_id="SYNTH-CRYPTO-BUY-001"
    )
    # Unquoted Dec exposes same-day order: Meta.ordering (-trade_date, -created_at) runs SELL first.
    _tx(tpl, "2025-12-01", "2", "10")
    _tx(tpl, "2025-12-10", "2", "30", hour=10)
    _tx(tpl, "2025-12-10", "1", "25", op=Op.SELL, hour=11)
    # Feb oversells 8 by 2 (clamped to 0 in Feb; raw -2 carries into Mar reopen + saveback).
    _tx(tpl, "2026-02-10", "10", "25", op=Op.SELL)
    _tx(tpl, "2026-03-05", "4", "30")
    _tx(tpl, "2026-03-15", "1", "30", saveback=True)
    _quote(tpl.instrument, "2026-03-31", "40")
    _assert_series(
        client,
        user,
        "crypto",
        [
            ("2025-12", 70.0, 55.0),
            ("2026-01", 176.0, 100.0),
            ("2026-02", 0.0, -250.0),
            ("2026-03", 120.0, 120.0),
        ],
    )


def test_monthly_funds_history_characterization(traded_context: tuple[APIClient, User]) -> None:
    """Characterize cross-month settlements, redemptions, transfers, and the 0.0001 threshold."""
    client, user = traded_context
    ws = user.memberships.get().workspace
    tpl = Transaction.objects.select_related("account", "instrument").get(
        external_id="SYNTH-FUND-BUY-001"
    )
    fund_a = tpl.instrument
    fund_b = Instrument.objects.create(
        kind=Instrument.Kind.FUND, name="Synthetic Target Fund", quote_currency="EUR"
    )
    InstrumentIdentifier.objects.create(
        instrument=fund_b,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value="SYNTH-FUND-002",
        is_primary=True,
    )
    WorkspaceInstrument.objects.create(workspace=ws, instrument=fund_b)
    # Cross-month settlement (Jan trade -> Feb settle) + Feb redemption.
    _tx(tpl, "2026-01-30", "5", "12", settled="2026-02-03")
    _tx(tpl, "2026-02-15", "3", "14", op=Op.SELL, flow=Flow.WITHDRAWAL, settled="2026-02-18")
    _quote(fund_a, "2026-02-28", "12")
    # Internal transfer leaves 0.0002 (> 0.0001 threshold) in fund_a and opens fund_b.
    _tx(
        tpl,
        "2026-03-05",
        "11.9998",
        "12",
        op=Op.TRANSFER_OUT,
        flow=Flow.INTERNAL,
        settled="2026-03-09",
    )
    _tx(
        tpl,
        "2026-03-05",
        "4",
        "25",
        op=Op.TRANSFER_IN,
        flow=Flow.INTERNAL,
        settled="2026-03-10",
        inst=fund_b,
    )
    _quote(fund_a, "2026-03-31", "10000")
    _quote(fund_b, "2026-03-31", "30")
    # Selling 0.0001 drops fund_a to 0.0001 (<= threshold), excluding it from valuation.
    _tx(
        tpl, "2026-04-10", "0.0001", "10000", op=Op.SELL, flow=Flow.WITHDRAWAL, settled="2026-04-12"
    )
    _assert_series(
        client,
        user,
        "funds",
        [
            ("2026-01", 110.0, 100.0),
            ("2026-02", 144.0, 18.0),
            ("2026-03", 122.0, 0.0),
            ("2026-04", 120.0, -1.0),
        ],
    )
