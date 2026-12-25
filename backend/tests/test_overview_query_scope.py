"""Regression tests for A1 overview market-scope query scaling and read isolation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from apps.accounts.models import Account
from apps.common.models import SummaryPreference
from apps.common.summary_preferences import SUMMARY_SOURCE_KEYS
from apps.market_data import fx
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceFxOverride,
    WorkspaceInstrument,
    WorkspaceMarketPriceOverride,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership
from apps.workspaces.services import provision_personal_workspace
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

OVERVIEW_URLS: tuple[str, str, str] = ("/api/overview", "/api/summary", "/api/net-worth-history")
QUOTED_AT = datetime(2026, 1, 31, 12, tzinfo=UTC)
RATE_DATE = date(2026, 1, 31)


@dataclass(frozen=True)
class _MultiOwnerEnv:
    space_a: Workspace
    space_b: Workspace
    shared: Workspace
    instrument: Instrument
    account_a: Account
    account_b: Account
    client_a: APIClient
    client_b: APIClient


@pytest.fixture(autouse=True)
def _forbid_fx_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_yahoo_chart(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected fx.yahoo_chart call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail_yahoo_chart)


@pytest.fixture
def overview_context(
    api_context: tuple[APIClient, User],
) -> tuple[APIClient, Workspace, list[MarketPrice]]:
    client, user = api_context
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(
        user=user, workspace=workspace, included_sources=list(SUMMARY_SOURCE_KEYS)
    )
    seeds = list(
        MarketPrice.objects.select_related("instrument").order_by("instrument_id", "quoted_at")
    )
    return client, workspace, seeds


def _measure_overview(client: APIClient) -> tuple[dict[str, Any], dict[str, int]]:
    """GET all overview routes and record their JSON payloads and exact SQL counts."""
    payloads: dict[str, Any] = {}
    sql_counts: dict[str, int] = {}
    for url in OVERVIEW_URLS:
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url)
        assert response.status_code == 200
        assert len(captured) > 0
        payloads[url] = response.json()
        sql_counts[url] = len(captured)
    return payloads, sql_counts


def _get_overview(client: APIClient) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    overview = client.get("/api/overview")
    summary = client.get("/api/summary")
    history = client.get("/api/net-worth-history")
    assert overview.status_code == 200
    assert summary.status_code == 200
    assert history.status_code == 200
    summary_payload = summary.json()
    history_payload = history.json()
    assert overview.json() == {"summary": summary_payload, "history": history_payload}
    return summary_payload, history_payload


def _breakdown(summary: dict[str, Any]) -> dict[str, float]:
    return {row["key"]: float(row["value"]) for row in summary["source_breakdown"]}


def _select_workspace(client: APIClient, target: Workspace) -> None:
    response = client.put(
        "/api/workspaces/current", {"workspace_id": str(target.pk)}, format="json"
    )
    assert response.status_code == 200


def _seed_daily_prices(seeds: list[MarketPrice], *, total_days: int) -> None:
    """Replicate each seed quote backwards across daily timestamps in the same month."""
    MarketPrice.objects.bulk_create(
        [
            MarketPrice(
                instrument_id=seed.instrument_id,
                quoted_at=seed.quoted_at - timedelta(days=offset),
                granularity=seed.granularity,
                close=max(seed.close - Decimal("1"), Decimal("0")),
                currency=seed.currency,
                source=seed.source,
            )
            for seed in seeds
            for offset in range(1, total_days)
        ]
    )


def _set_price_override(
    workspace: Workspace,
    instrument: Instrument,
    close: str,
    *,
    quoted_at: datetime = QUOTED_AT,
    currency: str = "EUR",
) -> WorkspaceMarketPriceOverride:
    return WorkspaceMarketPriceOverride.objects.create(
        workspace=workspace,
        instrument=instrument,
        quoted_at=quoted_at,
        close=Decimal(close),
        currency=currency,
        source="manual",
    )


def _set_fx_override(workspace: Workspace, rate: str) -> WorkspaceFxOverride:
    return WorkspaceFxOverride.objects.create(
        workspace=workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=RATE_DATE,
        rate=Decimal(rate),
    )


def _build_multi_owner_env(
    *,
    prefix: str,
    quote_currency: str,
    quantities: tuple[str, str],
    unit_price: str,
    base_unit_prices: tuple[str, str],
    owner_a_views_b: bool = False,
    seed_history_days: int = 1,
) -> _MultiOwnerEnv:
    owner_a, owner_b = (
        User.objects.create_user(email=f"{prefix}-{tag}@example.com", password="synthetic-password")
        for tag in ("a", "b")
    )
    space_a = provision_personal_workspace(owner_a).workspace
    space_b = provision_personal_workspace(owner_b).workspace
    shared = Workspace.objects.create(
        name=f"Synthetic {prefix} shared", slug=f"{prefix}-space-shared"
    )

    memberships = [(shared, owner_a, "owner"), (shared, owner_b, "editor")]
    if owner_a_views_b:
        memberships.append((space_b, owner_a, "viewer"))
    for ws, member, role in memberships:
        WorkspaceMembership.objects.create(workspace=ws, user=member, role=role)

    prefs = [(owner_b, shared)]
    if owner_a_views_b:
        prefs.extend((owner_a, ws) for ws in (space_a, space_b, shared))
    for member, ws in prefs:
        SummaryPreference.objects.create(user=member, workspace=ws, included_sources=["stocks"])

    isin = f"SYNTH-{prefix.upper()}-{quote_currency}-001"
    instrument = Instrument.objects.create(
        kind=Instrument.Kind.STOCK,
        name=f"Synthetic Scope Stock {isin}",
        quote_currency=quote_currency,
    )
    InstrumentIdentifier.objects.create(
        instrument=instrument,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value=isin,
        venue="",
        is_primary=True,
    )

    price = Decimal(unit_price)
    accounts: list[Account] = []
    for ws, label, qty_str, base_str in (
        (space_a, "A", quantities[0], base_unit_prices[0]),
        (space_b, "B", quantities[1], base_unit_prices[1]),
    ):
        qty, base_price = Decimal(qty_str), Decimal(base_str)
        account = Account.objects.create(
            workspace=ws,
            name=f"Synthetic {prefix} {label} Stocks",
            kind=Account.Kind.STOCKS,
            currency=quote_currency,
        )
        WorkspaceInstrument.objects.create(workspace=ws, instrument=instrument)
        Transaction.objects.create(
            account=account,
            instrument=instrument,
            trade_date=date(2026, 1, 10),
            operation_type=Transaction.OperationType.BUY,
            cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
            quantity=qty,
            unit_price=price,
            net_amount=qty * price,
            currency=quote_currency,
            base_currency="EUR",
            base_unit_price=base_price,
            base_net_amount=qty * base_price,
        )
        accounts.append(account)

    seed_price = MarketPrice.objects.create(
        instrument=instrument,
        quoted_at=QUOTED_AT,
        granularity=MarketPrice.Granularity.SPOT,
        close=price,
        currency=quote_currency,
        source="synthetic",
    )
    if seed_history_days > 1:
        _seed_daily_prices([seed_price], total_days=seed_history_days)

    client_a, client_b = APIClient(), APIClient()
    client_a.force_authenticate(owner_a)
    client_b.force_authenticate(owner_b)
    _select_workspace(client_b, shared)
    return _MultiOwnerEnv(
        space_a, space_b, shared, instrument, accounts[0], accounts[1], client_a, client_b
    )


def _assert_overview_total(client: APIClient, expected: float) -> None:
    summary, history = _get_overview(client)
    assert summary["net_worth"] == expected
    if expected == 0.0:
        assert history == []
    else:
        assert history[-1]["total"] == expected
        assert history[-1]["source_totals"]["stocks"] == expected


def _assert_overview_status(client: APIClient, status_code: int) -> None:
    payloads: list[Any] = []
    for url in OVERVIEW_URLS:
        response = client.get(url)
        assert response.status_code == status_code
        payloads.append(response.json())
    assert all(payload == payloads[0] for payload in payloads[1:])


@pytest.mark.parametrize(
    "with_overrides", [False, True], ids=["without_overrides", "with_overrides"]
)
def test_overview_sql_count_is_invariant_from_1_to_30_prices_per_instrument(
    overview_context: tuple[APIClient, Workspace, list[MarketPrice]],
    with_overrides: bool,
) -> None:
    """Adding 29 historical EUR quotes per instrument must add zero SQL queries."""
    client, workspace, seeds = overview_context
    assert len(seeds) == 3
    assert {seed.currency for seed in seeds} == {"EUR"}

    if with_overrides:
        by_kind = {seed.instrument.kind: seed for seed in seeds}
        for kind, close in ((Instrument.Kind.STOCK, "80"), (Instrument.Kind.FUND, "15")):
            seed = by_kind[kind]
            _set_price_override(workspace, seed.instrument, close, quoted_at=seed.quoted_at)

    baseline_payloads, baseline_sql_counts = _measure_overview(client)
    assert baseline_payloads["/api/overview"] == {
        "summary": baseline_payloads["/api/summary"],
        "history": baseline_payloads["/api/net-worth-history"],
    }
    assert (
        baseline_sql_counts["/api/overview"]
        == baseline_sql_counts["/api/summary"]
        == baseline_sql_counts["/api/net-worth-history"]
    )
    summary_payload = baseline_payloads["/api/summary"]
    breakdown = _breakdown(summary_payload)
    if with_overrides:
        assert breakdown["stocks"] == 160.0
        assert breakdown["funds"] == 150.0
    else:
        assert summary_payload["summary_sources"] == list(SUMMARY_SOURCE_KEYS)
        assert breakdown["funds"] > 0 and breakdown["stocks"] > 0 and breakdown["crypto"] > 0

    _seed_daily_prices(seeds, total_days=30)
    assert MarketPrice.objects.count() == 90

    scaled_payloads, scaled_sql_counts = _measure_overview(client)
    for url in OVERVIEW_URLS:
        assert scaled_payloads[url] == baseline_payloads[url]
        assert scaled_sql_counts[url] == baseline_sql_counts[url], (
            f"{url} SQL count grew from {baseline_sql_counts[url]} (1 price/instrument) "
            f"to {scaled_sql_counts[url]} (30 prices/instrument)"
        )


def test_overview_reads_reflect_override_mutations_between_requests(
    overview_context: tuple[APIClient, Workspace, list[MarketPrice]],
) -> None:
    """Sequential overview reads must observe override create, update, and delete."""
    client, workspace, seeds = overview_context
    _seed_daily_prices(seeds, total_days=30)
    stock_seed = next(seed for seed in seeds if seed.instrument.kind == Instrument.Kind.STOCK)

    def stock_totals() -> tuple[float, float]:
        summary, history = _get_overview(client)
        return _breakdown(summary)["stocks"], float(history[-1]["source_totals"]["stocks"])

    assert stock_totals() == (110.0, 110.0)

    override = _set_price_override(
        workspace, stock_seed.instrument, "80", quoted_at=stock_seed.quoted_at
    )
    assert stock_totals() == (160.0, 160.0)

    override.close = Decimal("95")
    override.save(update_fields=["close", "updated_at"])
    assert stock_totals() == (190.0, 190.0)

    override.delete()
    assert stock_totals() == (110.0, 110.0)


def test_overview_isolates_market_scope_across_workspace_switches_and_revoked_shares() -> None:
    """Scope switches and revoked shares must never leak cached owner overrides or FX."""
    # Use only the price matching the stored FX rate date so USD valuation makes no Yahoo calls.
    env = _build_multi_owner_env(
        prefix="scope",
        quote_currency="USD",
        quantities=("10", "10"),
        unit_price="100",
        base_unit_prices=("50", "80"),
        owner_a_views_b=True,
        seed_history_days=1,
    )

    # Space A: 10 * 120 * 0.5 = 600 EUR; Space B: 10 * 200 * 0.8 = 1600 EUR.
    # Shared decoy overrides (300 * 0.95) must never override owner A's market scope.
    for ws, fx_rate, close in (
        (env.space_a, "0.5", "120"),
        (env.space_b, "0.8", "200"),
        (env.shared, "0.95", "300"),
    ):
        _set_fx_override(ws, fx_rate)
        _set_price_override(ws, env.instrument, close, currency="USD")

    share = AssetShare.objects.create(
        target=env.shared, account=env.account_a, access=AssetShare.Access.READ
    )

    for target, expected in (
        (env.space_a, 600.0),
        (env.space_b, 1600.0),
        (env.shared, 600.0),
        (env.space_a, 600.0),
    ):
        _select_workspace(env.client_a, target)
        _assert_overview_total(env.client_a, expected)

    _assert_overview_total(env.client_b, 600.0)
    revoked = env.client_a.delete(f"/api/workspaces/shares/{share.pk}")
    assert revoked.status_code == 204
    _assert_overview_total(env.client_b, 0.0)


def test_overview_enforces_multi_owner_market_scope_conflicts_across_reads() -> None:
    """All overview routes must reject conflicting multi-owner settings without stale caching."""
    env = _build_multi_owner_env(
        prefix="multi",
        quote_currency="EUR",
        quantities=("4", "6"),
        unit_price="20",
        base_unit_prices=("20", "20"),
        seed_history_days=30,
    )
    for account in (env.account_a, env.account_b):
        AssetShare.objects.create(target=env.shared, account=account, access=AssetShare.Access.READ)

    override_a = _set_price_override(env.space_a, env.instrument, "25")
    override_b = _set_price_override(env.space_b, env.instrument, "25")

    # Phase 1: Compatible owners succeed (4 + 6 = 10 shares at 25 EUR).
    _assert_overview_total(env.client_b, 250.0)

    # Phase 2: Conflicting price override rejects all overview routes.
    override_a.close = Decimal("30")
    override_a.save(update_fields=["close", "updated_at"])
    _assert_overview_status(env.client_b, 400)

    # Phase 3: Aligning both owners resolves the conflict on the next read.
    override_b.close = Decimal("30")
    override_b.save(update_fields=["close", "updated_at"])
    _assert_overview_total(env.client_b, 300.0)

    # Phase 4: Conflicting FX override rejects all routes; deleting it restores reads.
    fx_conflict = _set_fx_override(env.space_a, "0.9")
    _assert_overview_status(env.client_b, 400)

    fx_conflict.delete()
    _assert_overview_total(env.client_b, 300.0)
