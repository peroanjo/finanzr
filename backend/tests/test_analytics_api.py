"""API, permission, isolation, and calculation tests for custom analytics boards."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from apps.accounts.models import Account, AccountSnapshot
from apps.analytics.models import AnalyticsBoard, BenchmarkPrice
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceInstrument,
)
from apps.portfolio.models import ManualAsset
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceMembership, WorkspaceSection
from apps.workspaces.section_templates import PatrimonyBucket, SectionEngine
from rest_framework.test import APIClient


def _auth_client(user: User, workspace: Workspace) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    session = client.session
    session["active_workspace_id"] = str(workspace.pk)
    session.save()
    return client


def _seed_analytics_workspace(workspace: Workspace) -> dict[str, object]:
    savings_section = WorkspaceSection.objects.create(
        workspace=workspace,
        name="Savings",
        slug="savings",
        engine=SectionEngine.BALANCE_ACCOUNTS,
        patrimony_bucket=PatrimonyBucket.LIQUID,
        sort_order=0,
    )
    stocks_section = WorkspaceSection.objects.create(
        workspace=workspace,
        name="ETFs",
        slug="etfs",
        engine=SectionEngine.TRADED_PORTFOLIO,
        patrimony_bucket=PatrimonyBucket.INVESTED,
        sort_order=1,
        config={
            "terminology_preset": "stocks",
            "allowed_instrument_kinds": ["stock", "etf"],
            "enable_transfers": False,
            "enable_splits": True,
            "enable_savebacks": True,
            "enable_candlesticks": False,
        },
    )

    savings_account = Account.objects.create(
        workspace=workspace,
        section=savings_section,
        tracking_mode=Account.TrackingMode.BALANCE,
        name="Cash Reserve",
        kind=Account.Kind.SAVINGS,
        provider_label="Demo Bank",
        currency="EUR",
    )
    for snap_date, val, contrib, earn in (
        (date(2025, 1, 31), Decimal("1000"), Decimal("1000"), Decimal("0")),
        (date(2025, 2, 28), Decimal("1010"), Decimal("0"), Decimal("10")),
        (date(2025, 3, 31), Decimal("1520"), Decimal("500"), Decimal("10")),
        (date(2025, 4, 30), Decimal("1540"), Decimal("0"), Decimal("20")),
    ):
        AccountSnapshot.objects.create(
            account=savings_account,
            date=snap_date,
            value=val,
            contribution=contrib,
            earnings=earn,
            currency="EUR",
            base_currency="EUR",
            base_value=val,
            base_contribution=contrib,
            base_earnings=earn,
        )

    broker_a = Account.objects.create(
        workspace=workspace,
        section=stocks_section,
        tracking_mode=Account.TrackingMode.TRADED,
        name="Broker Alpha",
        kind=Account.Kind.STOCKS,
        provider_label="Alpha",
        currency="EUR",
    )
    broker_b = Account.objects.create(
        workspace=workspace,
        section=stocks_section,
        tracking_mode=Account.TrackingMode.TRADED,
        name="Broker Beta",
        kind=Account.Kind.STOCKS,
        provider_label="Beta",
        currency="EUR",
    )

    etf = Instrument.objects.create(
        kind=Instrument.Kind.ETF,
        name="Global Equity ETF",
        quote_currency="EUR",
        metadata={"asset_class": "Equity"},
    )
    InstrumentIdentifier.objects.create(
        instrument=etf,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value="IE00SYNTH0001",
        is_primary=True,
    )
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=etf)

    # Same ETF held across two different brokers
    Transaction.objects.create(
        account=broker_a,
        instrument=etf,
        trade_date=date(2025, 1, 15),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("10"),
        net_amount=Decimal("1000"),
        unit_price=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
        base_net_amount=Decimal("1000"),
        base_unit_price=Decimal("100"),
        fx_rate_to_base=Decimal("1"),
    )
    Transaction.objects.create(
        account=broker_b,
        instrument=etf,
        trade_date=date(2025, 1, 15),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("5"),
        net_amount=Decimal("500"),
        unit_price=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
        base_net_amount=Decimal("500"),
        base_unit_price=Decimal("100"),
        fx_rate_to_base=Decimal("1"),
    )

    for px_date, close in (
        (date(2025, 1, 15), Decimal("100")),
        (date(2025, 2, 15), Decimal("115")),
        (date(2025, 3, 15), Decimal("92")),
        (date(2025, 4, 15), Decimal("120")),
    ):
        MarketPrice.objects.create(
            instrument=etf,
            quoted_at=datetime(px_date.year, px_date.month, px_date.day, 18, 0, tzinfo=UTC),
            granularity=MarketPrice.Granularity.DAY,
            close=close,
            currency="EUR",
            source="test",
        )
    MarketPrice.objects.create(
        instrument=etf,
        quoted_at=datetime(2025, 4, 15, 18, 0, tzinfo=UTC),
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("120"),
        currency="EUR",
        source="test",
    )

    manual = ManualAsset.objects.create(
        workspace=workspace,
        name="Vintage Watch",
        asset_class="Collectibles",
        subtype="Other",
        provider_label="Self",
        value=Decimal("600"),
        currency="EUR",
        valued_at=date(2025, 4, 15),
    )

    return {
        "savings_section": savings_section,
        "stocks_section": stocks_section,
        "savings_account": savings_account,
        "broker_a": broker_a,
        "broker_b": broker_b,
        "etf": etf,
        "manual": manual,
    }


@pytest.mark.django_db
def test_catalog_and_mixed_granularity_deduplication(api_session: tuple[APIClient, User]) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    seeded = _seed_analytics_workspace(workspace)

    catalog = client.get("/api/analytics/catalog")
    assert catalog.status_code == 200
    body = catalog.json()
    assert body["base_currency"] == "EUR"
    assert body["can_publish"] is True
    assert len(body["metrics"]) >= 15
    assert len(body["presets"]) >= 5
    assert len(body["assets"]["instruments"]) == 1
    assert body["assets"]["instruments"][0]["account_count"] == 2
    assert len(body["assets"]["manual_assets"]) == 1

    # 1) Instrument aggregated across both brokers -> 15 shares * 120 = 1800 EUR
    etf = seeded["etf"]
    broker_a = seeded["broker_a"]
    stocks_section = seeded["stocks_section"]
    assert isinstance(etf, Instrument)
    assert isinstance(broker_a, Account)
    assert isinstance(stocks_section, WorkspaceSection)

    agg_res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "table",
            "scope": {"instruments": [str(etf.pk)], "grouping": "instrument"},
            "metrics": [
                "current_value",
                "invested_capital",
                "total_pnl",
                "twr",
                "mwr_xirr",
                "max_drawdown",
                "annualized_volatility",
            ],
            "timeframe": {"range": "all", "granularity": "auto"},
        },
        format="json",
    )
    assert agg_res.status_code == 200
    agg_data = agg_res.json()
    assert agg_data["matched_assets"] == 2
    assert agg_data["effective_granularity"] == "day"
    assert len(agg_data["data"]["rows"]) == 1
    row = agg_data["data"]["rows"][0]["metrics"]
    assert row["current_value"] == 1800.0
    assert row["invested_capital"] == 1500.0
    assert row["total_pnl"] == 300.0
    assert row["twr"] is not None and row["twr"] > 0.19
    assert row["max_drawdown"] is not None and row["max_drawdown"] < -0.19

    # 2) Specific (account + instrument) position -> 10 shares * 120 = 1200 EUR
    pos_res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "kpi",
            "scope": {
                "positions": [{"account_id": str(broker_a.pk), "instrument_id": str(etf.pk)}],
                "grouping": "position",
            },
            "metrics": ["current_value", "invested_capital"],
            "timeframe": {"range": "all", "granularity": "day"},
        },
        format="json",
    )
    assert pos_res.status_code == 200
    pos_items = {item["key"]: item["value"] for item in pos_res.json()["data"]["items"]}
    assert pos_items["current_value"] == 1200.0
    assert pos_items["invested_capital"] == 1000.0

    # 3) Overlapping section + account + position + missing UUID -> canonical deduplication
    dedup_res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "kpi",
            "scope": {
                "sections": [str(stocks_section.pk), str(uuid4())],
                "accounts": [str(broker_a.pk)],
                "instruments": [str(etf.pk)],
                "positions": [{"account_id": str(broker_a.pk), "instrument_id": str(etf.pk)}],
                "grouping": "total",
            },
            "metrics": ["current_value"],
            "timeframe": {"range": "all"},
        },
        format="json",
    )
    assert dedup_res.status_code == 200
    dedup_body = dedup_res.json()
    assert dedup_body["matched_assets"] == 2
    assert dedup_body["ignored_references"] == 1
    assert "some_references_unavailable" in dedup_body["notices"]
    assert dedup_body["data"]["items"][0]["value"] == 1800.0


@pytest.mark.django_db
def test_manual_assets_and_time_series_downgrade_notices(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    _seed_analytics_workspace(workspace)

    # Mixed assets in a daily time series -> downgrades to month & notifies manual exclusion
    res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "time_series",
            "scope": {"grouping": "total"},
            "series_metric": "twr_index",
            "timeframe": {"range": "all", "granularity": "day"},
        },
        format="json",
    )
    assert res.status_code == 200
    body = res.json()
    assert body["effective_granularity"] == "month"
    assert "granularity_downgraded_to_month" in body["notices"]
    assert "manual_assets_excluded_from_series" in body["notices"]
    assert len(body["data"]["series"]) == 1
    assert len(body["data"]["series"][0]["points"]) >= 2

    # Breakdown across all assets includes manual asset (1540 + 1800 + 600 = 3940)
    br = client.post(
        "/api/analytics/query",
        {
            "widget_type": "breakdown",
            "scope": {"grouping": "asset_class"},
            "breakdown_metric": "current_value",
            "chart_style": "donut",
        },
        format="json",
    )
    assert br.status_code == 200
    assert br.json()["data"]["total"] == 3940.0


@pytest.mark.django_db
def test_shared_workspace_private_vs_published_visibility_and_member_removal() -> None:
    workspace = Workspace.objects.create(
        name="Household Shared",
        slug="household-shared",
        base_currency="EUR",
    )
    owner_user = User.objects.create_user(
        email="owner-a@example.com", password="synthetic-password"
    )
    editor_user = User.objects.create_user(
        email="editor-a@example.com", password="synthetic-password"
    )
    viewer_user = User.objects.create_user(
        email="viewer-a@example.com", password="synthetic-password"
    )
    outsider_ws = Workspace.objects.create(
        name="Other WS",
        slug="other-ws",
        base_currency="EUR",
    )
    outsider_user = User.objects.create_user(
        email="outsider@example.com", password="synthetic-password"
    )

    WorkspaceMembership.objects.create(
        workspace=workspace, user=owner_user, role=WorkspaceMembership.Role.OWNER
    )
    WorkspaceMembership.objects.create(
        workspace=workspace, user=editor_user, role=WorkspaceMembership.Role.EDITOR
    )
    viewer_membership = WorkspaceMembership.objects.create(
        workspace=workspace, user=viewer_user, role=WorkspaceMembership.Role.VIEWER
    )
    WorkspaceMembership.objects.create(
        workspace=outsider_ws, user=outsider_user, role=WorkspaceMembership.Role.OWNER
    )
    _seed_analytics_workspace(workspace)

    owner_client = _auth_client(owner_user, workspace)
    editor_client = _auth_client(editor_user, workspace)
    viewer_client = _auth_client(viewer_user, workspace)
    outsider_client = _auth_client(outsider_user, outsider_ws)

    # Viewer CANNOT create a workspace-published board
    denied = viewer_client.post(
        "/api/analytics/boards",
        {"name": "Public Attempt", "visibility": "workspace"},
        format="json",
    )
    assert denied.status_code == 403

    # Viewer CAN create a private board and add widgets to it
    priv = viewer_client.post(
        "/api/analytics/boards",
        {"name": "My Private View", "visibility": "private"},
        format="json",
    )
    assert priv.status_code == 201
    priv_id = priv.json()["id"]
    assert priv.json()["can_edit"] is True
    assert priv.json()["can_publish"] is False

    w_res = viewer_client.post(
        f"/api/analytics/boards/{priv_id}/widgets",
        {
            "title": "Total KPI",
            "layout_span": "full",
            "definition": {
                "widget_type": "kpi",
                "scope": {"grouping": "total"},
                "metrics": ["current_value"],
            },
        },
        format="json",
    )
    assert w_res.status_code == 201

    # Viewer CANNOT publish their private board to workspace
    pub_denied = viewer_client.patch(
        f"/api/analytics/boards/{priv_id}",
        {"visibility": "workspace"},
        format="json",
    )
    assert pub_denied.status_code == 403

    # Owner CANNOT see viewer's private board in list or detail/execute
    assert owner_client.get("/api/analytics/boards").json() == []
    assert owner_client.get(f"/api/analytics/boards/{priv_id}").status_code == 404
    assert owner_client.get(f"/api/analytics/boards/{priv_id}/execute").status_code == 404

    # Editor creates a private board, then publishes it to workspace
    ed_board = editor_client.post(
        "/api/analytics/boards",
        {"name": "Team Risk Board", "visibility": "private"},
        format="json",
    )
    assert ed_board.status_code == 201
    ed_board_id = ed_board.json()["id"]
    assert viewer_client.get(f"/api/analytics/boards/{ed_board_id}").status_code == 404

    published = editor_client.patch(
        f"/api/analytics/boards/{ed_board_id}",
        {"visibility": "workspace"},
        format="json",
    )
    assert published.status_code == 200
    assert published.json()["visibility"] == "workspace"

    # Now viewer can see and execute the published board, but cannot edit or delete it
    v_exec = viewer_client.get(f"/api/analytics/boards/{ed_board_id}/execute")
    assert v_exec.status_code == 200
    assert v_exec.json()["board"]["can_edit"] is False
    assert (
        viewer_client.patch(
            f"/api/analytics/boards/{ed_board_id}", {"name": "Hacked"}, format="json"
        ).status_code
        == 403
    )
    assert viewer_client.delete(f"/api/analytics/boards/{ed_board_id}").status_code == 403

    # Outsider from another workspace cannot access either board
    assert outsider_client.get(f"/api/analytics/boards/{ed_board_id}").status_code == 404
    assert outsider_client.get(f"/api/analytics/boards/{ed_board_id}/execute").status_code == 404

    # Removing viewer from workspace cleans up viewer's private boards, keeps workspace boards
    del_member = owner_client.delete(f"/api/workspaces/members/{viewer_membership.pk}")
    assert del_member.status_code == 200
    assert not AnalyticsBoard.objects.filter(pk=priv_id).exists()
    assert AnalyticsBoard.objects.filter(pk=ed_board_id).exists()


@pytest.mark.django_db
def test_demo_user_can_run_adhoc_query_but_cannot_save_boards() -> None:
    workspace = Workspace.objects.create(
        name="Demo WS",
        slug="demo-analytics-ws",
        base_currency="EUR",
    )
    demo_user = User.objects.create_user(
        email="demo-analytics@example.com",
        password="synthetic-password",
        role=User.Role.DEMO,
    )
    WorkspaceMembership.objects.create(
        workspace=workspace, user=demo_user, role=WorkspaceMembership.Role.OWNER
    )
    _seed_analytics_workspace(workspace)
    demo_client = _auth_client(demo_user, workspace)

    query_res = demo_client.post(
        "/api/analytics/query",
        {
            "widget_type": "kpi",
            "scope": {"grouping": "total"},
            "metrics": ["current_value"],
        },
        format="json",
    )
    assert query_res.status_code == 200
    assert query_res.json()["data"]["items"][0]["value"] == 3940.0

    save_res = demo_client.post(
        "/api/analytics/boards",
        {"name": "Demo Save", "visibility": "private"},
        format="json",
    )
    assert save_res.status_code == 403


@pytest.mark.django_db
def test_benchmarks_base100_pme_and_relative_metrics(
    api_session: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    seeded = _seed_analytics_workspace(workspace)
    etf = seeded["etf"]
    assert isinstance(etf, Instrument)

    # Seed cached benchmark prices for curated IWDA.AS and a custom ticker
    for px_date, close in (
        (date(2025, 1, 15), Decimal("100")),
        (date(2025, 2, 15), Decimal("110")),
        (date(2025, 3, 15), Decimal("99")),
        (date(2025, 4, 15), Decimal("112")),
    ):
        BenchmarkPrice.objects.create(
            ticker="IWDA.AS",
            price_date=px_date,
            close=close,
            currency="EUR",
        )
        BenchmarkPrice.objects.create(
            ticker="SYNTH-IDX",
            price_date=px_date,
            close=close,
            currency="EUR",
        )

    # Prevent remote network calls during test
    monkeypatch.setattr(
        "apps.api.analytics_benchmarks.yahoo_chart",
        lambda *_a, **_kw: ({}, []),
    )

    # Create a custom workspace benchmark
    create_bm = client.post(
        "/api/analytics/benchmarks",
        {
            "ticker": "synth-idx",
            "name": "Synthetic World Index",
            "currency": "EUR",
            "return_type": "total_return",
        },
        format="json",
    )
    assert create_bm.status_code == 201
    custom_bm = create_bm.json()
    assert custom_bm["ticker"] == "SYNTH-IDX"
    assert custom_bm["ref"].startswith("custom:")

    # 1) Base-100 chart comparing ETF against curated IWDA benchmark
    ts_res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "time_series",
            "scope": {"instruments": [str(etf.pk)], "grouping": "instrument"},
            "series_metric": "twr_index",
            "benchmarks": ["preset:iwda"],
            "timeframe": {"range": "all", "granularity": "day"},
        },
        format="json",
    )
    assert ts_res.status_code == 200
    series = ts_res.json()["data"]["series"]
    assert len(series) == 2
    bm_series = next(item for item in series if item.get("is_benchmark"))
    assert bm_series["ticker"] == "IWDA.AS"
    assert bm_series["points"][0]["value"] == 100.0
    assert bm_series["points"][-1]["value"] == 112.0

    # 2) Mirror Portfolio (PME) on Value chart:
    # 1500 EUR invested on 2025-01-15 at benchmark 100 -> 15 * 112 = 1680 EUR vs 1800 actual
    pme_res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "time_series",
            "scope": {"instruments": [str(etf.pk)], "grouping": "total"},
            "series_metric": "value",
            "compare_invested": True,
            "compare_benchmark_pme": True,
            "benchmarks": [custom_bm["ref"]],
            "timeframe": {"range": "all", "granularity": "day"},
        },
        format="json",
    )
    assert pme_res.status_code == 200
    pme_series = pme_res.json()["data"]["series"]
    mirror = next(item for item in pme_series if item.get("is_pme"))
    assert mirror["points"][-1]["value"] == 1680.0

    # 3) Table with benchmark_rows + relative metrics (excess_return, beta, correlation)
    tbl_res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "table",
            "scope": {"instruments": [str(etf.pk)], "grouping": "instrument"},
            "benchmarks": ["preset:iwda"],
            "metrics": [
                "current_value",
                "twr",
                "excess_return",
                "beta",
                "correlation",
                "tracking_error",
            ],
            "timeframe": {"range": "all", "granularity": "day"},
        },
        format="json",
    )
    assert tbl_res.status_code == 200
    tbl = tbl_res.json()["data"]
    assert tbl["primary_benchmark"]["ticker"] == "IWDA.AS"
    assert len(tbl["benchmark_rows"]) == 1
    bm_row = tbl["benchmark_rows"][0]
    assert bm_row["metrics"]["current_value"] is None
    assert bm_row["metrics"]["twr"] == pytest.approx(0.12, abs=0.001)
    etf_metrics = tbl["rows"][0]["metrics"]
    assert etf_metrics["excess_return"] == pytest.approx(0.08, abs=0.002)
    assert etf_metrics["beta"] is not None and etf_metrics["beta"] > 1.0
    assert etf_metrics["correlation"] is not None and etf_metrics["correlation"] > 0.9

    # Delete custom benchmark
    del_bm = client.delete(f"/api/analytics/benchmarks/{custom_bm['id']}")
    assert del_bm.status_code == 204


@pytest.mark.django_db
def test_instrument_benchmark_resolves_via_transactions_and_merges_fetched_history(
    api_session: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    seeded = _seed_analytics_workspace(workspace)
    etf = seeded["etf"]
    assert isinstance(etf, Instrument)

    # Give the ETF a Yahoo ticker and remove the WorkspaceInstrument link so it is
    # visible only through transactions (same as a shared-account holding).
    InstrumentIdentifier.objects.create(
        instrument=etf,
        scheme=InstrumentIdentifier.Scheme.YAHOO,
        value="SYNTH.DE",
        is_primary=True,
    )
    WorkspaceInstrument.objects.filter(workspace=workspace, instrument=etf).delete()

    # Keep only 2 recent MarketPrice rows, then simulate Yahoo returning full history
    MarketPrice.objects.filter(instrument=etf).delete()
    MarketPrice.objects.create(
        instrument=etf,
        quoted_at=datetime(2025, 4, 14, 18, 0, tzinfo=UTC),
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("119"),
        currency="EUR",
        source="test",
    )
    MarketPrice.objects.create(
        instrument=etf,
        quoted_at=datetime(2025, 4, 15, 18, 0, tzinfo=UTC),
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("120"),
        currency="EUR",
        source="test",
    )

    monkeypatch.setattr(
        "apps.api.analytics_benchmarks.yahoo_chart",
        lambda ticker, **_kw: (
            (
                {"currency": "EUR"},
                [
                    {"fecha": "2025-01-15", "close": 100.0},
                    {"fecha": "2025-02-15", "close": 110.0},
                    {"fecha": "2025-03-15", "close": 105.0},
                    {"fecha": "2025-04-15", "close": 120.0},
                ],
            )
            if ticker == "SYNTH.DE"
            else ({}, [])
        ),
    )

    res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "time_series",
            "scope": {"grouping": "total"},
            "series_metric": "twr_index",
            "benchmarks": [f"instrument:{etf.pk}"],
            "timeframe": {"range": "all", "granularity": "month"},
        },
        format="json",
    )
    assert res.status_code == 200
    body = res.json()
    assert "benchmark_data_unavailable" not in body["notices"]
    bm = next(item for item in body["data"]["series"] if item.get("is_benchmark"))
    assert bm["ticker"] == "SYNTH.DE"
    assert len(bm["points"]) >= 3


@pytest.mark.django_db
def test_twr_uses_weekly_history_before_daily_cache_starts_without_step_jump(
    api_session: tuple[APIClient, User],
) -> None:
    """Reproduce a 2-year window where one fund has WEEK history in year 1 and DAY in year 2."""
    client, user = api_session
    workspace = user.memberships.get().workspace
    seeded = _seed_analytics_workspace(workspace)
    broker_a = seeded["broker_a"]
    etf = seeded["etf"]
    assert isinstance(broker_a, Account)
    assert isinstance(etf, Instrument)

    # Second ETF bought on 2024-06-01 with WEEK prices in 2024 and DAY prices starting 2025-03-01
    etf2 = Instrument.objects.create(
        kind=Instrument.Kind.ETF,
        name="Synthetic World 2",
        quote_currency="EUR",
    )
    InstrumentIdentifier.objects.create(
        instrument=etf2,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value="IE00SYNTH0002",
        is_primary=True,
    )
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=etf2)
    Transaction.objects.create(
        account=broker_a,
        instrument=etf2,
        trade_date=date(2024, 6, 1),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("20"),
        net_amount=Decimal("2000"),
        unit_price=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
        base_net_amount=Decimal("2000"),
        base_unit_price=Decimal("100"),
        fx_rate_to_base=Decimal("1"),
    )
    for px_date, close in (
        (date(2025, 1, 15), Decimal("110")),
        (date(2025, 2, 15), Decimal("112")),
    ):
        MarketPrice.objects.create(
            instrument=etf2,
            quoted_at=datetime(px_date.year, px_date.month, px_date.day, 18, 0, tzinfo=UTC),
            granularity=MarketPrice.Granularity.WEEK,
            close=close,
            currency="EUR",
            source="test",
        )
    for px_date, close in (
        (date(2025, 3, 15), Decimal("114")),
        (date(2025, 4, 15), Decimal("116")),
    ):
        MarketPrice.objects.create(
            instrument=etf2,
            quoted_at=datetime(px_date.year, px_date.month, px_date.day, 18, 0, tzinfo=UTC),
            granularity=MarketPrice.Granularity.DAY,
            close=close,
            currency="EUR",
            source="test",
        )

    res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "time_series",
            "scope": {"instruments": [str(etf.pk), str(etf2.pk)], "grouping": "total"},
            "series_metric": "twr_index",
            "timeframe": {
                "range": "custom",
                "start": "2025-01-15",
                "end": "2025-04-15",
                "granularity": "auto",
            },
        },
        format="json",
    )
    assert res.status_code == 200
    pts = res.json()["data"]["series"][0]["points"]
    # Max single-step jump should reflect real market moves (<= 15%), never an artificial cliff
    for prev, curr in zip(pts, pts[1:], strict=False):
        step_pct = abs((curr["value"] - prev["value"]) / prev["value"])
        assert step_pct < 0.25
    # End wealth index should be around ~111 (weighted average of +20% and +5.45%)
    assert 105.0 <= pts[-1]["value"] <= 118.0


@pytest.mark.django_db
def test_trailing_annualized_returns_on_table_and_benchmarks(
    api_session: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """cagr_1y / cagr_2y / cagr_3y compute strict trailing returns even on a 1Y widget."""
    client, user = api_session
    workspace = user.memberships.get().workspace

    section = WorkspaceSection.objects.create(
        workspace=workspace,
        name="Trailing ETFs",
        slug="trailing-etfs",
        engine=SectionEngine.TRADED_PORTFOLIO,
        config={"terminology_preset": "etfs", "allowed_instrument_kinds": ["etf"]},
        sort_order=99,
    )
    account = Account.objects.create(
        workspace=workspace,
        section=section,
        tracking_mode=Account.TrackingMode.TRADED,
        kind=Account.Kind.STOCKS,
        name="Broker Trailing",
        currency="EUR",
    )
    long_etf = Instrument.objects.create(
        kind=Instrument.Kind.ETF,
        name="Long History ETF",
        quote_currency="EUR",
    )
    short_etf = Instrument.objects.create(
        kind=Instrument.Kind.ETF,
        name="Recent ETF",
        quote_currency="EUR",
    )
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=long_etf)
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=short_etf)

    # Long ETF held for 3 full years (2023-04-15 -> 2026-04-15) at +10%/yr
    Transaction.objects.create(
        account=account,
        instrument=long_etf,
        trade_date=date(2023, 4, 15),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("10"),
        net_amount=Decimal("1000"),
        unit_price=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
        base_net_amount=Decimal("1000"),
        base_unit_price=Decimal("100"),
        fx_rate_to_base=Decimal("1"),
    )
    # Short ETF held only 14 months (2025-02-15 -> 2026-04-15)
    Transaction.objects.create(
        account=account,
        instrument=short_etf,
        trade_date=date(2025, 2, 15),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("10"),
        net_amount=Decimal("1000"),
        unit_price=Decimal("100"),
        currency="EUR",
        base_currency="EUR",
        base_net_amount=Decimal("1000"),
        base_unit_price=Decimal("100"),
        fx_rate_to_base=Decimal("1"),
    )
    for px_date, close in (
        (date(2023, 4, 15), Decimal("100")),
        (date(2024, 4, 15), Decimal("110")),
        (date(2025, 4, 15), Decimal("121")),
        (date(2026, 4, 15), Decimal("133.1")),
    ):
        MarketPrice.objects.create(
            instrument=long_etf,
            quoted_at=datetime(px_date.year, px_date.month, px_date.day, 18, 0, tzinfo=UTC),
            granularity=MarketPrice.Granularity.DAY,
            close=close,
            currency="EUR",
            source="test",
        )
        BenchmarkPrice.objects.create(
            ticker="IWDA.AS",
            price_date=px_date,
            close=close,
            currency="EUR",
        )
    for px_date, close in (
        (date(2025, 2, 15), Decimal("100")),
        (date(2025, 4, 15), Decimal("100")),
        (date(2026, 4, 15), Decimal("120")),
    ):
        MarketPrice.objects.create(
            instrument=short_etf,
            quoted_at=datetime(px_date.year, px_date.month, px_date.day, 18, 0, tzinfo=UTC),
            granularity=MarketPrice.Granularity.DAY,
            close=close,
            currency="EUR",
            source="test",
        )

    monkeypatch.setattr(
        "apps.api.analytics_benchmarks.yahoo_chart",
        lambda *_a, **_kw: ({}, []),
    )

    # Query with a 1-year custom window ending 2026-04-15, requesting cagr_1y / cagr_2y / cagr_3y
    res = client.post(
        "/api/analytics/query",
        {
            "widget_type": "table",
            "scope": {
                "instruments": [str(long_etf.pk), str(short_etf.pk)],
                "grouping": "instrument",
            },
            "benchmarks": ["preset:iwda"],
            "metrics": ["current_value", "cagr_1y", "cagr_2y", "cagr_3y"],
            "timeframe": {
                "range": "custom",
                "start": "2025-04-15",
                "end": "2026-04-15",
                "granularity": "day",
            },
        },
        format="json",
    )
    assert res.status_code == 200
    data = res.json()["data"]
    rows_by_label = {row["label"]: row["metrics"] for row in data["rows"]}

    long_m = rows_by_label["Long History ETF"]
    assert long_m["cagr_1y"] == pytest.approx(0.10, abs=0.005)
    assert long_m["cagr_2y"] == pytest.approx(0.10, abs=0.005)
    assert long_m["cagr_3y"] == pytest.approx(0.10, abs=0.005)

    short_m = rows_by_label["Recent ETF"]
    assert short_m["cagr_1y"] == pytest.approx(0.20, abs=0.005)
    assert short_m["cagr_2y"] is None
    assert short_m["cagr_3y"] is None

    bm_m = data["benchmark_rows"][0]["metrics"]
    assert bm_m["cagr_1y"] == pytest.approx(0.10, abs=0.005)
    assert bm_m["cagr_2y"] == pytest.approx(0.10, abs=0.005)
    assert bm_m["cagr_3y"] == pytest.approx(0.10, abs=0.005)
