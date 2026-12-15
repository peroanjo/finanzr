"""Regression tests for multi-account query scaling on portfolio-analysis and overview."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, NamedTuple

import pytest
from apps.accounts.models import Account, FinancialProvider
from apps.common.models import SummaryPreference
from apps.market_data import fx, yahoo
from apps.market_data.models import (
    FxRate,
    Instrument,
    MarketPrice,
    WorkspaceFxOverride,
    WorkspaceMarketPriceOverride,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

FX_QUOTED_AT = datetime(2026, 2, 1, 12, tzinfo=UTC)
USD_EUR: dict[str, Any] = {
    "quote_currency": "USD",
    "base_currency": "EUR",
    "rate_date": date(2026, 2, 1),
}
# (origin, source_key, account_kind, identifier, unit_price, provider_type)
CLASS_SPECS: tuple[tuple[str, str, str, str, Decimal, str], ...] = (
    ("fund", "funds", Account.Kind.FUNDS, "SYNTH-FUND-001", Decimal("11"), "bank"),
    ("stock", "stocks", Account.Kind.STOCKS, "SYNTH-STOCK-001", Decimal("55"), "broker"),
    ("crypto", "crypto", Account.Kind.CRYPTO, "BTC", Decimal("22"), "exchange"),
)


class TradedEnv(NamedTuple):
    client: APIClient
    workspace: Workspace
    templates: dict[str, Transaction]


@pytest.fixture(autouse=True)
def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected market-data network call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    for attr in ("quote_price", "chart", "search"):
        monkeypatch.setattr(yahoo, attr, fail)


@pytest.fixture
def traded_env(traded_context: tuple[APIClient, User]) -> TradedEnv:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(
        user=user, workspace=workspace, included_sources=[s[1] for s in CLASS_SPECS]
    )
    for origin, _, account_kind, _, _, provider_type in CLASS_SPECS:
        provider = FinancialProvider.objects.create(
            slug=f"synth-{origin}-{provider_type}",
            name=f"Synthetic {origin.title()} {provider_type.title()}",
            provider_type=provider_type,
        )
        Account.objects.filter(workspace=workspace, kind=account_kind).update(
            provider=provider, provider_label=""
        )
    txs = Transaction.objects.select_related("account", "account__provider", "instrument")
    templates = {tx.instrument.kind: tx for tx in txs if tx.instrument is not None}
    return TradedEnv(client=client, workspace=workspace, templates=templates)


def _clone_buy(
    template: Transaction, *, name: str, quantity: Decimal, trade_date: date | None = None
) -> None:
    ext = f"synth:{name.lower().replace(' ', '-')}"
    account = copy.copy(template.account)
    account.pk, account.name, account.external_id = uuid.uuid4(), name, f"acc:{ext}"
    account.save(force_insert=True)

    tx = copy.copy(template)
    assert tx.unit_price is not None
    tx.pk, tx.account, tx.external_id, tx.quantity = uuid.uuid4(), account, ext, quantity
    if trade_date is not None:
        tx.trade_date = trade_date
        if tx.settlement_date is not None:
            tx.settlement_date = trade_date
        tx.fx_rate_date = tx.settlement_date or trade_date
    tx.net_amount = tx.base_net_amount = tx.quantity * tx.unit_price
    tx.save(force_insert=True)


def _fetch_both(client: APIClient) -> tuple[dict[str, Any], dict[str, Any], tuple[int, int]]:
    payloads: list[dict[str, Any]] = []
    counts: list[int] = []
    for url in ("/api/portfolio-analysis", "/api/overview"):
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url)
        assert response.status_code == 200
        assert len(captured) > 0
        payloads.append(response.json())
        counts.append(len(captured))
    return payloads[0], payloads[1], (counts[0], counts[1])


def _assert_totals(
    portfolio: dict[str, Any],
    overview: dict[str, Any],
    expected_classes: dict[str, float],
    *,
    check_history: bool = False,
) -> dict[str, dict[str, Any]]:
    expected_total = sum(expected_classes.values())
    assert portfolio["total"] == pytest.approx(expected_total)
    assert overview["summary"]["net_worth"] == pytest.approx(expected_total)
    breakdown = {row["key"]: float(row["value"]) for row in overview["summary"]["source_breakdown"]}
    for key, class_total in expected_classes.items():
        assert breakdown[key] == pytest.approx(class_total)
        if check_history:
            assert overview["history"][-1]["source_totals"][key] == pytest.approx(class_total)
    return {item["cuenta"]: item for item in portfolio["items"]}


def test_portfolio_analysis_and_overview_sql_count_is_invariant_across_12_accounts(
    traded_env: TradedEnv,
) -> None:
    """Spreading the same 3 instruments across 12 accounts per class must not grow SQL count."""
    assert Instrument.objects.count() == 3
    base_portfolio, base_overview, base_sql = _fetch_both(traded_env.client)
    assert len(base_portfolio["items"]) == 3
    expected_classes = {spec[1]: 110.0 for spec in CLASS_SPECS}
    _assert_totals(base_portfolio, base_overview, expected_classes)

    expected_accounts: dict[str, tuple[str, str, str, float]] = {}
    for origin, source_key, _, ident, price, _ in CLASS_SPECS:
        template = traded_env.templates[origin]
        assert template.account.provider is not None
        provider_name = template.account.provider.name
        expected_accounts[template.account.name] = (origin, ident, provider_name, 110.0)
        for idx in range(2, 13):
            name = f"Synthetic {origin} account {idx:02d}"
            _clone_buy(template, name=name, quantity=Decimal(idx))
            value = float(Decimal(idx) * price)
            expected_accounts[name] = (origin, ident, provider_name, value)
            expected_classes[source_key] += value

    assert Instrument.objects.count() == 3
    assert [
        Account.objects.filter(workspace=traded_env.workspace, kind=s[2]).count()
        for s in CLASS_SPECS
    ] == [12, 12, 12]

    scaled_portfolio, scaled_overview, scaled_sql = _fetch_both(traded_env.client)
    assert scaled_sql == base_sql, (
        f"/api/portfolio-analysis SQL: {base_sql[0]} -> {scaled_sql[0]}; "
        f"/api/overview SQL: {base_sql[1]} -> {scaled_sql[1]}"
    )

    items = _assert_totals(scaled_portfolio, scaled_overview, expected_classes, check_history=True)
    assert set(items) == set(expected_accounts)
    for account_name, (origin, ident, platform, expected_value) in expected_accounts.items():
        row = items[account_name]
        assert (row["origen"], row["identificador"], row["plataforma"]) == (origin, ident, platform)
        assert row["valor"] == pytest.approx(expected_value)


def test_portfolio_analysis_and_overview_per_account_splits_fx_and_override_mutations(
    traded_env: TradedEnv,
) -> None:
    """Verify per-account split/FX math and sequential override mutations without network."""
    # Seeded StockSplit is 2:1 on 2025-01-01: pre-split 3 -> 6 shares; post-split stays 2 & 4.
    for origin, name, qty, trade_date in (
        ("stock", "Synthetic stocks pre-split", Decimal("3"), date(2024, 6, 1)),
        ("stock", "Synthetic stocks post-split", Decimal("4"), date(2026, 1, 20)),
        ("fund", "Synthetic funds secondary", Decimal("20"), None),
        ("crypto", "Synthetic crypto secondary", Decimal("8"), None),
    ):
        _clone_buy(traded_env.templates[origin], name=name, quantity=qty, trade_date=trade_date)

    stock = traded_env.templates["stock"].instrument
    fund = traded_env.templates["fund"].instrument
    assert stock is not None and fund is not None
    MarketPrice.objects.create(
        instrument=stock,
        quoted_at=FX_QUOTED_AT,
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("100"),
        currency="USD",
        source="synthetic-usd",
    )
    FxRate.objects.create(**USD_EUR, rate=Decimal("0.8"), source="synthetic-fx")

    def assert_state(stock_eur: float, fund_eur: float = 11.0) -> None:
        portfolio, overview, _ = _fetch_both(traded_env.client)
        items = _assert_totals(
            portfolio, overview, {"stocks": 12 * stock_eur, "funds": 30 * fund_eur, "crypto": 286.0}
        )
        for account_name, expected_value in {
            "Synthetic stocks pre-split": 6 * stock_eur,
            "Synthetic stocks": 2 * stock_eur,
            "Synthetic stocks post-split": 4 * stock_eur,
            "Synthetic funds": 10 * fund_eur,
            "Synthetic funds secondary": 20 * fund_eur,
            "Synthetic crypto": 110.0,
            "Synthetic crypto secondary": 176.0,
        }.items():
            assert items[account_name]["valor"] == pytest.approx(expected_value)

    def override_price(
        instrument: Instrument, close: str, currency: str
    ) -> WorkspaceMarketPriceOverride:
        return WorkspaceMarketPriceOverride.objects.create(
            workspace=traded_env.workspace,
            instrument=instrument,
            quoted_at=FX_QUOTED_AT,
            close=Decimal(close),
            currency=currency,
            source="manual",
        )

    assert_state(stock_eur=80.0, fund_eur=11.0)

    stock_override = override_price(stock, "125", "USD")
    fund_override = override_price(fund, "15", "EUR")
    assert_state(stock_eur=100.0, fund_eur=15.0)

    fx_override = WorkspaceFxOverride.objects.create(
        workspace=traded_env.workspace, **USD_EUR, rate=Decimal("0.5")
    )
    assert_state(stock_eur=62.5, fund_eur=15.0)

    stock_override.close = Decimal("150")
    stock_override.save(update_fields=["close", "updated_at"])
    fx_override.rate = Decimal("0.6")
    fx_override.save(update_fields=["rate", "updated_at"])
    assert_state(stock_eur=90.0, fund_eur=15.0)

    for override in (stock_override, fund_override, fx_override):
        override.delete()
    assert_state(stock_eur=80.0, fund_eur=11.0)
