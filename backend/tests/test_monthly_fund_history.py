"""Regression tests for incremental monthly fund valuation in Overview."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from copy import copy
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from apps.accounts.models import Account
from apps.common.models import SummaryPreference
from apps.market_data import fx, yahoo
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceInstrument,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace
from rest_framework.test import APIClient

from finanzr.domain import funds as domain_funds
from finanzr.domain import traded_history as domain_traded_history

from .measure_history import _seed_fund_control


@pytest.fixture(autouse=True)
def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected market-data network call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    monkeypatch.setattr(yahoo, "quote_price", fail)
    monkeypatch.setattr(yahoo, "chart", fail)
    monkeypatch.setattr(yahoo, "search", fail)


def _enable_funds_only(user: User) -> Workspace:
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(user=user, workspace=workspace, included_sources=["funds"])
    return workspace


def _get_overview_with_fund_counts(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[dict[str, Any], Counter[str]]:
    counts: Counter[str] = Counter()

    with monkeypatch.context() as mp:
        accumulator_cls = getattr(domain_funds, "FundPositionAccumulator", None)
        if accumulator_cls is not None:
            original_apply = accumulator_cls.apply

            def count_apply(self: Any, order: Mapping[str, Any]) -> None:
                counts[str(order.get("isin") or "")] += 1
                original_apply(self, order)

            mp.setattr(accumulator_cls, "apply", count_apply)

        original_calc = getattr(domain_traded_history, "calculate_fund_positions", None)
        if original_calc is not None:

            def count_calc(orders: Iterable[Mapping[str, Any]], *args: Any, **kwargs: Any) -> Any:
                materialized = list(orders)
                for order in materialized:
                    counts[str(order.get("isin") or "")] += 1
                return original_calc(materialized, *args, **kwargs)

            mp.setattr(domain_traded_history, "calculate_fund_positions", count_calc)

        response = client.get("/api/overview")

    assert response.status_code == 200, response.content[:300]
    payload = response.json()
    assert isinstance(payload, dict)
    return payload, counts


def _add_spot_price(instrument: Instrument, quoted_at: datetime, close: str) -> None:
    MarketPrice.objects.create(
        instrument=instrument,
        quoted_at=quoted_at,
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal(close),
        currency="EUR",
        source="synthetic-fixture",
    )


def _build_fund_tx(
    template: Transaction,
    pk_int: int,
    instrument: Instrument,
    trade_date: date,
    qty: str,
    price: str,
    *,
    settlement_date: date | None = None,
    is_sell: bool = False,
) -> Transaction:
    tx = copy(template)
    tx.pk = UUID(int=pk_int)
    tx.instrument = instrument
    tx.external_id = f"fund-tx-{pk_int}"
    tx.trade_date = trade_date
    tx.settlement_date = tx.fx_rate_date = settlement_date or (trade_date + timedelta(days=2))
    tx.quantity = Decimal(qty)
    tx.unit_price = tx.base_unit_price = Decimal(price)
    tx.net_amount = tx.base_net_amount = tx.quantity * tx.unit_price
    op, flow, prov = (
        (Transaction.OperationType.SELL, Transaction.CashFlowType.WITHDRAWAL, "REEMBOLSO")
        if is_sell
        else (Transaction.OperationType.BUY, Transaction.CashFlowType.CONTRIBUTION, "SUSCRIPCION")
    )
    tx.operation_type, tx.cash_flow_type, tx.provider_operation_type = op, flow, prov
    tx.raw_metadata = {"legacy_name": instrument.name}
    return tx


@pytest.mark.django_db
def test_overview_applies_each_fund_movement_once_in_order(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Overview applies each in-order fund movement once across 120 months."""
    client, user = traded_context
    _enable_funds_only(user)
    _seed_fund_control(120, 240)

    payload, counts = _get_overview_with_fund_counts(client, monkeypatch)

    assert len(payload["history"]) == 120
    assert counts.total() == 240
    assert counts["SYNTH-FUND-001"] == 240


@pytest.mark.django_db
def test_late_settlement_replays_within_bound_and_matches_aggregate_policy(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Late settlement preserves exact aggregate-cost monthly values with bounded replays."""
    client, user = traded_context
    _enable_funds_only(user)

    template_tx = Transaction.objects.get(account__kind=Account.Kind.FUNDS)
    fund = template_tx.instrument
    Transaction.objects.all().delete()
    MarketPrice.objects.filter(instrument=fund).delete()

    # Hand-computed aggregate-cost expectations:
    # 2025-01: B (buy 10 @ 10 = 100), no price -> net_invested = 100.00
    # 2025-02: B+C (buy 20, cost 300), no price -> net_invested = 300.00
    # 2025-03: B+C+D (sell 5; avg_buy = 15), no price -> 300 - 75 = 225.00
    # 2025-04: A settles late (traded Jan 10; buy 20 @ 12 = 240); bought 40, cost 540,
    #          avg_buy = 13.50, sold 5 -> net_invested = 540 - 67.50 = 472.50
    # 2025-05: spot close 16.25 on 35 units -> 35 * 16.25 = 568.75
    # 2025-06: E (sell 35) -> net_qty = 0 <= 0.0001 -> closed = 0.00
    specs = (
        (4001, date(2025, 1, 10), date(2025, 4, 5), "20", "12", False),
        (4002, date(2025, 1, 15), date(2025, 1, 17), "10", "10", False),
        (4003, date(2025, 2, 10), date(2025, 2, 12), "10", "20", False),
        (4004, date(2025, 3, 10), date(2025, 3, 12), "5", "25", True),
        (4005, date(2025, 5, 10), date(2025, 6, 12), "35", "18", True),
    )
    movements = [
        _build_fund_tx(template_tx, pk, fund, tr, q, p, settlement_date=st, is_sell=sell)
        for pk, tr, st, q, p, sell in specs
    ]
    Transaction.objects.bulk_create(movements)
    _add_spot_price(fund, datetime(2025, 5, 31, 12, tzinfo=UTC), "16.25")

    payload, counts = _get_overview_with_fund_counts(client, monkeypatch)

    by_month = {row["fecha"]: row["total"] for row in payload["history"]}
    assert by_month == {
        "2025-01": pytest.approx(100.0),
        "2025-02": pytest.approx(300.0),
        "2025-03": pytest.approx(225.0),
        "2025-04": pytest.approx(472.5),
        "2025-05": pytest.approx(568.75),
        "2025-06": pytest.approx(0.0),
    }
    assert payload["summary"]["net_worth"] == pytest.approx(0.0)

    # Exactness bound proves order independence: each movement is applied once with no replay.
    assert counts["SYNTH-FUND-001"] == len(movements)
    assert counts.total() == len(movements)


@pytest.mark.django_db
def test_two_fund_instruments_apply_each_isin_once_and_sum_totals(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two fund ISINs each apply their movements once and combine into monthly totals."""
    client, user = traded_context
    workspace = _enable_funds_only(user)

    template_tx = Transaction.objects.get(account__kind=Account.Kind.FUNDS)
    first_fund = template_tx.instrument
    second_fund = Instrument.objects.create(
        kind=Instrument.Kind.FUND,
        name="Synthetic Fund Two",
        quote_currency="EUR",
        metadata={"asset_class": "Renta fija", "subtype": "Europe"},
    )
    for scheme, value in (
        (InstrumentIdentifier.Scheme.ISIN, "SYNTH-FUND-002"),
        (InstrumentIdentifier.Scheme.YAHOO, "SYNTH-FUND-2-EUR"),
    ):
        InstrumentIdentifier.objects.create(
            instrument=second_fund, scheme=scheme, value=value, venue="", is_primary=True
        )
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=second_fund)

    Transaction.objects.all().delete()
    MarketPrice.objects.filter(instrument__in=(first_fund, second_fund)).delete()

    schedule = (
        (first_fund, 1, "5", "10"),
        (first_fund, 10, "5", "10"),
        (second_fund, 15, "4", "25"),
    )
    rows = [
        _build_fund_tx(template_tx, 5000 + month * 10 + i, inst, date(2025, month, day), qty, price)
        for month in range(1, 13)
        for i, (inst, day, qty, price) in enumerate(schedule)
    ]
    Transaction.objects.bulk_create(rows)

    quoted_at = datetime(2025, 12, 31, 12, tzinfo=UTC)
    _add_spot_price(first_fund, quoted_at, "12")
    _add_spot_price(second_fund, quoted_at, "30")

    payload, counts = _get_overview_with_fund_counts(client, monkeypatch)

    by_month = {row["fecha"]: row["total"] for row in payload["history"]}
    assert len(by_month) == 12
    assert by_month["2025-01"] == pytest.approx(200.0)
    assert by_month["2025-11"] == pytest.approx(2200.0)
    assert by_month["2025-12"] == pytest.approx(2880.0)
    assert payload["summary"]["net_worth"] == pytest.approx(2880.0)

    assert counts["SYNTH-FUND-001"] == 24
    assert counts["SYNTH-FUND-002"] == 12
    assert counts.total() == 36
