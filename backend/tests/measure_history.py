"""Opt-in history and portfolio query-cost probe (run explicitly with pytest -s)."""

from __future__ import annotations

import gc
import hashlib
import math
import os
import statistics
import time
import tracemalloc
from collections.abc import Iterable, Mapping
from copy import copy
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

import pytest
from apps.accounts.models import Account, FinancialProvider
from apps.common.models import SummaryPreference
from apps.market_data import fx, yahoo
from apps.market_data.models import StockSplit
from apps.transactions.models import Transaction
from apps.users.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from finanzr.domain import funds as domain_funds
from finanzr.domain import traded_history as domain_traded_history
from finanzr.domain.positions import PositionAccumulator

RUNS = max(1, int(os.environ.get("MEASURE_HISTORY_RUNS", "21")))
SCENARIOS = (
    (1, 12, 600, False),
    (12, 12, 600, False),
    (1, 120, 600, False),
    (1, 12, 120, False),
    (1, 12, 12, True),
    (1, 12, 120, True),
)


@pytest.fixture(autouse=True)
def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected market-data network call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    monkeypatch.setattr(yahoo, "quote_price", fail)
    monkeypatch.setattr(yahoo, "chart", fail)
    monkeypatch.setattr(yahoo, "search", fail)


def _seed_control(
    accounts: int,
    months: int,
    tx_count: int,
    linked_provider: bool,
    *,
    include_splits: bool = True,
) -> None:
    template_tx = Transaction.objects.get(account__kind=Account.Kind.STOCKS)
    template_account = template_tx.account
    Transaction.objects.all().delete()
    if not include_splits:
        StockSplit.objects.all().delete()
    provider = None
    if linked_provider:
        provider = FinancialProvider.objects.create(
            slug="synth-stock-broker",
            name="Synthetic broker",
            provider_type=FinancialProvider.ProviderType.BROKER,
        )
    pool: list[Account] = []
    for j in range(accounts):
        account = copy(template_account)
        account.pk = UUID(int=100 + j)
        account.external_id = account.name = f"Synthetic {j}"
        if provider is not None:
            account.provider = provider
            account.provider_label = ""
        account.save(force_insert=True)
        pool.append(account)
    rows: list[Transaction] = []
    for i in range(tx_count):
        tx = copy(template_tx)
        tx.pk = UUID(int=1000 + i)
        tx.account = pool[i % accounts]
        tx.external_id = str(i)
        offset = months - 1 - (i * months // tx_count)
        tx.trade_date = tx.settlement_date = date(2026 - offset // 12, 12 - offset % 12, 1)
        rows.append(tx)
    Transaction.objects.bulk_create(rows)


def _seed_fund_control(months: int, tx_count: int) -> None:
    template_tx = Transaction.objects.get(account__kind=Account.Kind.FUNDS)
    Transaction.objects.all().delete()
    per_month = tx_count // months
    assert tx_count % months == 0 and 1 <= per_month <= 26
    rows: list[Transaction] = []
    for i in range(tx_count):
        tx = copy(template_tx)
        tx.pk = UUID(int=10_000 + i)
        tx.external_id = f"fund-{i}"
        offset = months - 1 - (i // per_month)
        day = (i % per_month) + 1
        trade_date = date(2026 - offset // 12, 12 - offset % 12, day)
        settlement_date = trade_date + timedelta(days=2)
        tx.trade_date = trade_date
        tx.settlement_date = settlement_date
        tx.fx_rate_date = settlement_date
        if i % 5 == 4:
            tx.operation_type = Transaction.OperationType.SELL
            tx.cash_flow_type = Transaction.CashFlowType.WITHDRAWAL
            tx.provider_operation_type = "REEMBOLSO"
            tx.quantity = Decimal("5")
            tx.unit_price = tx.base_unit_price = Decimal("10")
            tx.net_amount = tx.base_net_amount = Decimal("50")
        else:
            tx.operation_type = Transaction.OperationType.BUY
            tx.cash_flow_type = Transaction.CashFlowType.CONTRIBUTION
            tx.provider_operation_type = "SUSCRIPCION"
            tx.quantity = Decimal("10")
            tx.unit_price = tx.base_unit_price = Decimal("10")
            tx.net_amount = tx.base_net_amount = Decimal("100")
        rows.append(tx)
    Transaction.objects.bulk_create(rows)


def _probe_sql_and_rows(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    *,
    row_kind: Literal["positions", "funds"] = "positions",
) -> tuple[bytes, int, int]:
    applied_orders = 0

    with monkeypatch.context() as mp:
        if row_kind == "funds":
            accumulator_cls = getattr(domain_funds, "FundPositionAccumulator", None)
            if accumulator_cls is not None:
                original_fund_apply = accumulator_cls.apply

                def count_fund_apply(self: Any, order: Mapping[str, Any]) -> None:
                    nonlocal applied_orders
                    applied_orders += 1
                    original_fund_apply(self, order)

                mp.setattr(accumulator_cls, "apply", count_fund_apply)

            original_calc = getattr(domain_traded_history, "calculate_fund_positions", None)
            if original_calc is not None:

                def count_calc(
                    orders: Iterable[Mapping[str, Any]],
                    *args: Any,
                    **kwargs: Any,
                ) -> Any:
                    nonlocal applied_orders
                    materialized = list(orders)
                    applied_orders += len(materialized)
                    return original_calc(materialized, *args, **kwargs)

                mp.setattr(domain_traded_history, "calculate_fund_positions", count_calc)
        else:
            original_apply = PositionAccumulator.apply

            def count_apply(self: PositionAccumulator, order: Mapping[str, Any]) -> None:
                nonlocal applied_orders
                applied_orders += 1
                original_apply(self, order)

            mp.setattr(PositionAccumulator, "apply", count_apply)

        with CaptureQueriesContext(connection) as queries:
            response = client.get(url)
            sql_count = len(queries)
    assert response.status_code == 200, response.content[:300]
    assert isinstance(response.json(), dict)
    return response.content, sql_count, applied_orders


def _measure_urls(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    *,
    row_kind: Literal["positions", "funds"] = "positions",
) -> None:
    for url in ("/api/overview", "/api/portfolio-analysis"):
        baseline, sql_count, input_rows = _probe_sql_and_rows(
            client, monkeypatch, url, row_kind=row_kind
        )
        wall_ms: list[float] = []
        cpu_ms: list[float] = []
        for _ in range(RUNS):
            cpu_start, wall_start = time.process_time(), time.perf_counter()
            response = client.get(url)
            wall_ms.append((time.perf_counter() - wall_start) * 1000)
            cpu_ms.append((time.process_time() - cpu_start) * 1000)
            assert response.status_code == 200 and response.content == baseline

        gc.collect()
        tracemalloc.start()
        try:
            traced = client.get(url)
            assert traced.status_code == 200 and traced.content == baseline
            peak_bytes = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

        p95_idx = min(RUNS - 1, math.ceil(0.95 * RUNS) - 1)
        digest = hashlib.sha256(baseline).hexdigest()[:12]
        print(
            f"{label} url={url} sql={sql_count} rows={input_rows} "
            f"med={statistics.median(wall_ms):.2f}ms p95={sorted(wall_ms)[p95_idx]:.2f}ms "
            f"cpu={statistics.median(cpu_ms):.2f}ms peak={peak_bytes}B "
            f"sha256={digest} bytes={len(baseline)}",
            flush=True,
        )


@pytest.mark.django_db
@pytest.mark.parametrize(("accounts", "months", "tx_count", "linked_provider"), SCENARIOS)
def test_history_cost(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
    accounts: int,
    months: int,
    tx_count: int,
    linked_provider: bool,
) -> None:
    client, _ = traded_context
    pref = client.patch("/api/auth/preferences", {"summary_sources": ["stocks"]}, format="json")
    assert pref.status_code == 200
    _seed_control(accounts, months, tx_count, linked_provider)
    _measure_urls(
        client,
        monkeypatch,
        f"P7 acc={accounts} months={months} tx={tx_count} prov={int(linked_provider)}",
    )


@pytest.mark.django_db
def test_history_cost_without_splits(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = traded_context
    pref = client.patch("/api/auth/preferences", {"summary_sources": ["stocks"]}, format="json")
    assert pref.status_code == 200
    _seed_control(1, 120, 600, False, include_splits=False)
    _measure_urls(client, monkeypatch, "P7 acc=1 months=120 tx=600 prov=0 splits=0")


@pytest.mark.django_db
@pytest.mark.parametrize("tx_count", (240, 2400))
def test_fund_history_cost(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
    tx_count: int,
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(user=user, workspace=workspace, included_sources=["funds"])
    _seed_fund_control(120, tx_count)
    _measure_urls(
        client,
        monkeypatch,
        f"P8 funds months=120 tx={tx_count}",
        row_kind="funds",
    )
