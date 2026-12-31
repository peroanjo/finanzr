"""ADR 0007 section management, sharing, and section-driven report contracts."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Never, cast
from uuid import uuid4

import pytest
from apps.accounts.models import Account, AccountSnapshot
from apps.api.sharing import (
    visible_market_rows_for_workspace,
    visible_section_accounts,
    visible_section_real_estate,
)
from apps.common.models import InstallationSettings
from apps.common.summary_preferences import SUMMARY_SOURCE_KEYS
from apps.market_data.fx import CurrencyConversionError
from apps.market_data.models import (
    FxRate,
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    StockSplit,
    WorkspaceFxOverride,
    WorkspaceMarketPriceOverride,
)
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateCashFlow, RealEstateInvestment
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership, WorkspaceSection
from apps.workspaces.section_services import backfill_workspace_sections, create_section
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

JAN = date(2026, 1, 15)
FEB = date(2026, 2, 28)
SECTIONS = "/api/sections"


@pytest.fixture(autouse=True)
def _separate_rate_limit_bucket(api_session: tuple[APIClient, User]) -> None:
    # Rate-limit counters outlive database rollbacks between tests.
    client, _user = api_session
    client.defaults["REMOTE_ADDR"] = "192.0.2.27"


def _balance(account: Account, value: str, *, day: date = JAN) -> AccountSnapshot:
    return AccountSnapshot.objects.create(
        account=account,
        date=day,
        value=Decimal(value),
        base_value=Decimal(value),
        contribution=Decimal("3.01"),
        earnings=Decimal("0.09"),
    )


def _member(workspace: Workspace, role: str) -> APIClient:
    user = User.objects.create_user(email=f"{role}-sections@example.test")
    WorkspaceMembership.objects.create(user=user, workspace=workspace, role=role)
    client = APIClient(REMOTE_ADDR="192.0.2.28")
    client.force_authenticate(user)
    return client


def _section(client: APIClient, template: str, **fields: Any) -> dict[str, Any]:
    response = client.post(SECTIONS, {"template_key": template, **fields}, format="json")
    assert response.status_code == 201, response.data
    return cast(dict[str, Any], response.json())


def test_section_crud_reorder_archive_and_move(api_session: tuple[APIClient, User]) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    savings = _section(client, "savings")
    reserve_response = client.post(
        SECTIONS,
        {"name": "Reserve", "engine": "balance_accounts", "patrimony_bucket": "liquid"},
        format="json",
    )
    assert reserve_response.status_code == 201
    reserve = reserve_response.json()
    project_section = _section(client, "real_estate_crowdfunding")
    savings_url = f"{SECTIONS}/{savings['id']}"
    target_url = f"{SECTIONS}/{reserve['id']}"
    projects_url = f"{SECTIONS}/{project_section['id']}"
    assert client.post(SECTIONS, {"name": "Missing engine"}, format="json").status_code == 400
    assert client.get(savings_url).json() == savings
    ordered = client.post(
        f"{SECTIONS}/reorder", {"section_ids": [reserve["id"], savings["id"]]}, format="json"
    )
    assert ordered.status_code == 200
    assert [row["id"] for row in ordered.json()] == [
        reserve["id"],
        savings["id"],
        project_section["id"],
    ]
    assert (
        client.post(
            f"{SECTIONS}/reorder",
            {"section_ids": [reserve["id"]] * 2},
            format="json",
        ).status_code
        == 400
    )

    account = Account.objects.create(
        workspace=workspace,
        name="Synthetic account",
        section_id=savings["id"],
        kind=Account.Kind.SAVINGS,
    )
    snapshot = _balance(account, "12.34")
    move = {"kind": "account", "resource_id": str(account.pk)}
    assert client.get(savings_url).json()["owned_resource_count"] == 1
    assert client.delete(savings_url).status_code == 409
    assert client.post(f"{projects_url}/move-resource", move, format="json").status_code == 400
    moved = client.post(f"{target_url}/move-resource", move, format="json")
    assert moved.status_code == 200
    assert moved.json()["owned_resource_count"] == 1
    account.refresh_from_db()
    assert str(account.section_id) == reserve["id"]
    assert account.snapshots.get().pk == snapshot.pk

    project = RealEstateInvestment.objects.create(
        workspace=workspace,
        name="Synthetic project",
        start_date=JAN,
        currency="EUR",
    )
    moved_project = client.post(
        f"{projects_url}/move-resource",
        {"kind": "real_estate", "resource_id": str(project.pk)},
        format="json",
    )
    assert moved_project.status_code == 200
    assert moved_project.json()["owned_resource_count"] == 1

    archived = client.patch(
        target_url,
        {
            "name": "Renamed reserve",
            "icon": "wallet",
            "color": "teal",
            "include_in_portfolio": True,
            "config": {"terminology_preset": "deposits"},
            "archived": True,
        },
        format="json",
    )
    assert archived.status_code == 200, archived.data
    assert archived.json()["archived_at"]
    assert archived.json()["name"] == "Renamed reserve"
    assert archived.json()["config"]["terminology_preset"] == "deposits"
    assert reserve["id"] not in [row["id"] for row in client.get(SECTIONS).json()]
    assert client.get(f"{SECTIONS}?include_archived=1").json()[0]["id"] == reserve["id"]
    assert client.post(f"{target_url}/move-resource", move, format="json").status_code == 400
    assert (
        client.patch(target_url, {"archived": False}, format="json").json()["archived_at"] is None
    )
    assert client.delete(savings_url).status_code == 204
    assert client.get(savings_url).status_code == 404


def test_section_catalog_starter_kits_and_installation_default(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    catalog = "/api/section-templates"
    es = client.get(catalog).json()
    assert es["templates"][0]["name"] == "Ahorro"
    assert es["starter_kits"][0]["name"] == "Clásico"
    assert (
        client.patch("/api/auth/preferences", {"language": "en"}, format="json").status_code == 200
    )
    en = client.get(catalog).json()
    assert en["templates"][0]["name"] == "Savings"
    assert en["starter_kits"][0]["name"] == "Classic"
    result = client.post(
        f"{SECTIONS}/apply-starter-kit",
        {"starter_kit": "mixed_investor"},
        format="json",
    )
    assert result.status_code == 201
    assert [row["template_key"] for row in result.json()] == [
        "savings",
        "mixed_portfolio",
        "real_estate_crowdfunding",
    ]
    assert result.json()[0]["name"] == "Savings"
    assert (
        client.post(
            f"{SECTIONS}/apply-starter-kit", {"starter_kit": "mixed_investor"}, format="json"
        ).json()
        == []
    )
    settings = "/api/installation/preferences"
    assert (
        client.patch(settings, {"default_starter_kit": "classic"}, format="json").status_code == 403
    )
    user.role = User.Role.ADMIN
    user.save(update_fields=("role",))
    assert client.patch(settings, {"default_starter_kit": "bad"}, format="json").status_code == 400
    saved = client.patch(settings, {"default_starter_kit": "simple_saver"}, format="json")
    assert saved.status_code == 200
    assert saved.json()["default_starter_kit"] == "simple_saver"
    assert client.get("/api/auth/me").json()["default_starter_kit"] == "simple_saver"


@pytest.mark.parametrize("role", ["editor", "viewer"])
def test_members_can_read_and_save_personal_preferences(
    api_session: tuple[APIClient, User],
    role: str,
) -> None:
    owner, user = api_session
    workspace = user.memberships.get().workspace
    saving = _section(owner, "savings")
    trades = _section(owner, "mixed_portfolio")
    client = _member(workspace, role)
    url = f"{SECTIONS}/{saving['id']}"
    assert client.get(SECTIONS).status_code == 200
    assert client.get(url).status_code == 200
    for response in (
        client.post(SECTIONS, {"template_key": "savings"}, format="json"),
        client.patch(url, {"archived": True}, format="json"),
        client.delete(url),
        client.post(f"{SECTIONS}/reorder", {"section_ids": [saving["id"]]}, format="json"),
        client.post(f"{SECTIONS}/apply-starter-kit", {"starter_kit": "classic"}, format="json"),
        client.post(
            f"{url}/move-resource", {"kind": "account", "resource_id": str(uuid4())}, format="json"
        ),
    ):
        assert response.status_code == 403

    preferences = "/api/auth/preferences"
    saved = client.patch(
        preferences,
        {
            "overview_section_ids": [trades["id"]],
            "overview_include_manual_assets": False,
            "portfolio_section_ids": [saving["id"]],
            "portfolio_include_manual_assets": False,
        },
        format="json",
    )
    assert saved.status_code == 200, saved.data
    assert saved.json()["overview_section_ids"] == [trades["id"]]
    assert saved.json()["portfolio_section_ids"] == [saving["id"]]
    assert saved.json()["overview_preference_scope"] == "personal"
    assert saved.json()["portfolio_preference_scope"] == "personal"
    assert client.get("/api/overview").json()["summary"]["overview_include_manual_assets"] is False
    assert client.get("/api/portfolio-analysis").json()["portfolio_include_manual_assets"] is False
    assert owner.get("/api/auth/me").json()["overview_preference_scope"] == "workspace_default"
    assert (
        client.patch(
            preferences,
            {"overview_section_ids": ["invalid"], "portfolio_section_ids": None},
            format="json",
        ).status_code
        == 400
    )
    assert client.get("/api/auth/me").json()["portfolio_section_ids"] == [saving["id"]]

    reset = client.patch(
        preferences,
        {"overview_section_ids": None, "portfolio_section_ids": None},
        format="json",
    )
    assert reset.status_code == 200
    assert reset.json()["overview_section_ids"] == [saving["id"]]
    assert reset.json()["portfolio_section_ids"] == [trades["id"]]
    assert reset.json()["overview_preference_scope"] == "workspace_default"
    assert reset.json()["portfolio_preference_scope"] == "workspace_default"


def test_section_and_share_placement_isolation(api_session: tuple[APIClient, User]) -> None:
    client, user = api_session
    source = user.memberships.get().workspace
    source_section = _section(client, "savings")
    account = Account.objects.create(
        workspace=source,
        section_id=source_section["id"],
        name="Shared balance",
        kind=Account.Kind.SAVINGS,
    )
    _balance(account, "33.17")
    target = Workspace.objects.create(name="Synthetic recipient", slug="sections-recipient")
    target_member = WorkspaceMembership.objects.create(workspace=target, user=user, role="editor")
    saving = create_section(
        WorkspaceMembership.objects.create(
            workspace=target,
            user=User.objects.create_user(email="target-owner@example.test"),
            role="owner",
        ),
        template_key="savings",
    )
    actor = target.memberships.get(role="owner")
    other = create_section(actor, template_key="deposits")
    traded = create_section(actor, template_key="mixed_portfolio")
    projects = create_section(actor, template_key="real_estate_crowdfunding")
    assert client.get(f"{SECTIONS}/{saving.pk}").status_code == 404
    assert (
        client.patch(
            "/api/auth/preferences", {"overview_section_ids": [str(saving.pk)]}, format="json"
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{SECTIONS}/reorder",
            {"section_ids": [str(saving.pk)]},
            format="json",
        ).status_code
        == 403
    )
    foreign = Account.objects.create(
        workspace=target,
        section=saving,
        name="Foreign account",
        kind=Account.Kind.SAVINGS,
    )
    assert (
        client.post(
            f"{SECTIONS}/{source_section['id']}/move-resource",
            {"kind": "account", "resource_id": str(foreign.pk)},
            format="json",
        ).status_code
        == 404
    )

    endpoint = "/api/workspaces/shares"
    body = {
        "kind": "account",
        "resource_id": str(account.pk),
        "target_id": str(target.pk),
        "access": "read",
    }
    for forbidden_id in (None, source_section["id"], str(traded.pk)):
        assert (
            client.post(
                endpoint,
                {**body, "target_section_id": forbidden_id},
                format="json",
            ).status_code
            == 400
        )
    shared = client.post(endpoint, {**body, "target_section_id": str(saving.pk)}, format="json")
    assert shared.status_code == 201, shared.data
    assert shared.json()["target_section_id"] == str(saving.pk)
    assert shared.json()["target_section_name"] == saving.name
    assert shared.json()["tracking_mode"] == "balance"
    shares_payload = client.get(endpoint).json()
    resource_row = next(row for row in shares_payload["resources"] if row["id"] == str(account.pk))
    assert resource_row["tracking_mode"] == "balance"
    target_row = next(row for row in shares_payload["targets"] if row["id"] == str(target.pk))
    assert {row["id"] for row in target_row["sections"]} == {
        str(saving.pk),
        str(other.pk),
        str(traded.pk),
        str(projects.pk),
    }
    target_client = APIClient()
    target_client.force_authenticate(actor.user)
    assert target_client.get(f"{SECTIONS}/{saving.pk}").json()["incoming_share_count"] == 1
    foreign.delete()
    assert target_client.delete(f"{SECTIONS}/{saving.pk}").status_code == 409
    assert target_client.get("/api/summary").json()["net_worth"] == 33.17
    detail = f"{endpoint}/{shared.json()['id']}"
    assert target_client.patch(detail, {"access": "edit"}, format="json").status_code == 403
    assert (
        client.patch(detail, {"target_section_id": source_section["id"]}, format="json").status_code
        == 400
    )
    updated = client.patch(
        detail,
        {"target_section_id": str(other.pk), "access": "edit"},
        format="json",
    )
    assert updated.status_code == 200, updated.data
    assert updated.json()["target_section_id"] == str(other.pk)
    assert updated.json()["access"] == "edit"
    assert list(visible_section_accounts(target, other)) == [account]
    assert not visible_section_accounts(
        target, WorkspaceSection.objects.get(pk=source_section["id"])
    ).exists()
    assert target_client.delete(f"{SECTIONS}/{saving.pk}").status_code == 204

    project = RealEstateInvestment.objects.create(
        workspace=source,
        name="Shared project",
        currency="EUR",
        start_date=JAN,
    )
    shared_project = client.post(
        endpoint,
        {
            **body,
            "kind": "real_estate",
            "resource_id": str(project.pk),
            "target_section_id": str(projects.pk),
        },
        format="json",
    )
    assert shared_project.status_code == 201
    assert list(visible_section_real_estate(target, projects)) == [project]
    manual = ManualAsset.objects.create(
        workspace=source, name="Loose asset", value=5, valued_at=JAN
    )
    manual_body = {**body, "kind": "manual_asset", "resource_id": str(manual.pk)}
    assert (
        client.post(
            endpoint,
            {**manual_body, "target_section_id": str(other.pk)},
            format="json",
        ).status_code
        == 400
    )
    assert client.post(endpoint, manual_body, format="json").json()["target_section_id"] is None

    # A grant stays stored while its source is archived, but its data is invisible.
    Workspace.objects.filter(pk=source.pk).update(archived_at=timezone.now())
    assert not visible_section_accounts(target, other).exists()
    assert not visible_section_real_estate(target, projects).exists()
    assert target_client.get("/api/summary").json()["net_worth"] == 0
    assert target_member.role == "editor"


@pytest.mark.usefixtures(
    "snapshot_context", "traded_context", "real_estate_context", "portfolio_context"
)
def test_backfill_preserves_legacy_totals_and_full_monthly_history(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    donor = Workspace.objects.create(name="Synthetic donor", slug="section-parity-donor")
    shared = Account.objects.create(workspace=donor, kind=Account.Kind.SAVINGS, name="Shared")
    _balance(shared, "100.31")
    _balance(shared, "123.57", day=FEB)
    AssetShare.objects.create(target=workspace, account=shared)
    project = RealEstateInvestment.objects.get(workspace=workspace)
    RealEstateCashFlow.objects.create(
        investment=project,
        amount=Decimal("43.87"),
        effective_date=FEB,
        flow_type=RealEstateCashFlow.FlowType.CAPITAL_RETURN,
    )
    ManualAsset.objects.filter(workspace=workspace).update(value=Decimal("48.43"))
    MarketPrice.objects.filter(instrument__kind=Instrument.Kind.STOCK).update(
        close=Decimal("55.17")
    )
    saved = client.patch(
        "/api/auth/preferences", {"summary_sources": list(SUMMARY_SOURCE_KEYS)}, format="json"
    )
    assert saved.status_code == 200
    legacy = client.get("/api/overview").json()
    legacy_portfolio = client.get("/api/portfolio-analysis").json()

    backfill_workspace_sections(workspace)
    current = client.get("/api/overview").json()
    portfolio = client.get("/api/portfolio-analysis").json()
    assert current["history"] == legacy["history"]
    assert {key: current["summary"][key] for key in legacy["summary"]} == legacy["summary"]
    assert current["summary"]["total_liquid"] == 1123.57
    assert current["summary"]["total_invested"] == 1834.9
    assert current["summary"]["has_cashflow_sections"] is True
    assert current["summary"]["manual_assets_value"] == 48.43
    assert portfolio["total"] == legacy_portfolio["total"]
    assert [(row["id"], row["valor"], row["peso"]) for row in portfolio["items"]] == [
        (row["id"], row["valor"], row["peso"]) for row in legacy_portfolio["items"]
    ]


def test_mixed_trades_and_latest_balance_across_reports(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    mixed = _section(client, "mixed_portfolio", include_in_net_worth=True)
    deposits = _section(client, "deposits", include_in_portfolio=True)
    account = Account.objects.create(
        workspace=workspace,
        name="Mixed account",
        kind=Account.Kind.STOCKS,
        section_id=mixed["id"],
    )
    balance = Account.objects.create(
        workspace=workspace,
        name="Base-valued deposits",
        kind=Account.Kind.SAVINGS,
        section_id=deposits["id"],
        currency="USD",
    )
    _balance(balance, "20.12")
    latest = _balance(balance, "43.21", day=FEB)
    AccountSnapshot.objects.filter(pk=latest.pk).update(currency="USD", value=Decimal("54.01"))
    for kind in Instrument.Kind.values:
        currency = "USD" if kind == Instrument.Kind.ETF else "EUR"
        instrument = Instrument.objects.create(
            kind=kind, name=f"Synthetic {kind}", quote_currency=currency
        )
        InstrumentIdentifier.objects.create(
            instrument=instrument,
            value=f"SYNTH-{kind.upper()}",
            scheme="crypto_symbol" if kind == Instrument.Kind.CRYPTO else "isin",
        )
        Transaction.objects.create(
            account=account,
            instrument=instrument,
            trade_date=JAN,
            operation_type="buy",
            quantity=2,
            unit_price=10,
            net_amount=20,
            base_net_amount=20,
            currency="EUR",
            base_currency="EUR",
            is_saveback=kind == Instrument.Kind.ETF,
        )
        MarketPrice.objects.create(
            instrument=instrument,
            quoted_at=datetime(2026, 2, 28, 12, tzinfo=UTC),
            close=Decimal("13.40"),
            granularity=MarketPrice.Granularity.SPOT,
            currency=currency,
        )
        if kind == Instrument.Kind.ETF:
            StockSplit.objects.create(
                workspace=workspace,
                instrument=instrument,
                effective_date=FEB,
                ratio=2,
                source="Synthetic split",
            )
    FxRate.objects.create(
        quote_currency="USD",
        base_currency="EUR",
        rate_date=FEB,
        rate=Decimal("0.75"),
        source="synthetic-fx",
    )
    overview = client.get("/api/overview").json()
    assert overview["summary"]["net_worth"] == 163.81
    assert overview["summary"]["total_liquid"] == 0.0
    assert overview["history"][-1]["source_totals"]["stocks"] == 67.0
    assert overview["history"][0]["source_contributions"]["stocks"] == 20.0

    portfolio = client.get("/api/portfolio-analysis").json()
    assert portfolio["total"] == 163.81
    items = {item["origen"]: item for item in portfolio["items"]}
    assert set(items) == {"stock", "etf", "crypto", "fund", "balance_account"}
    assert items["etf"]["section_id"] == mixed["id"]
    assert items["etf"]["valor"] == 40.2
    assert items["balance_account"]["valor"] == 43.21
    assert items["balance_account"]["section_id"] == deposits["id"]

    exposure = client.get("/api/fx-rates/exposure").json()
    assert exposure["total_value"] == 163.81
    assert exposure["foreign_value"] == 83.41
    assert sum(row["position_count"] for row in exposure["currencies"]) == 5
    assert {entry["section_id"] for row in exposure["currencies"] for entry in row["sources"]} == {
        mixed["id"],
        deposits["id"],
    }

    InstallationSettings.objects.update(default_summary_sources=[])
    for section in (mixed, deposits):
        assert (
            client.patch(
                f"{SECTIONS}/{section['id']}",
                {"archived": True},
                format="json",
            ).status_code
            == 200
        )
    assert client.get("/api/summary").json()["section_breakdown"] == []
    assert client.get("/api/summary").json()["net_worth"] == 0
    assert client.get("/api/portfolio-analysis").json()["total"] == 0
    assert client.get("/api/fx-rates/exposure").json()["total_value"] == 0


def test_section_list_counts_use_constant_queries(api_session: tuple[APIClient, User]) -> None:
    client, user = api_session
    actor = user.memberships.get()
    first = create_section(actor, template_key="savings")
    with CaptureQueriesContext(connection) as initial:
        assert client.get(SECTIONS).status_code == 200
    for idx in range(8):
        section = create_section(actor, name=f"Synthetic reserve {idx}", engine="balance_accounts")
        Account.objects.create(
            workspace=actor.workspace,
            name=f"Synthetic account {idx}",
            kind=Account.Kind.SAVINGS,
            section=section,
        )
    with CaptureQueriesContext(connection) as expanded:
        rows = client.get(SECTIONS).json()
    assert len(expanded) == len(initial)
    assert rows[0]["id"] == str(first.pk)
    assert [row["owned_resource_count"] for row in rows] == [0] + [1] * 8


@pytest.mark.usefixtures("traded_context")
def test_section_reports_batch_trades_and_prices_across_sections(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    actor = user.memberships.get()
    mixed = create_section(actor, template_key="mixed_portfolio", include_in_net_worth=True)
    Account.objects.filter(workspace=actor.workspace).update(section=mixed)
    reports = ("/api/overview", "/api/portfolio-analysis", "/api/fx-rates/exposure")

    def get_reports() -> tuple[list[int], list[float]]:
        queries, totals = [], []
        for url in reports:
            with CaptureQueriesContext(connection) as captured:
                result = client.get(url)
            assert result.status_code == 200
            data = result.json()
            queries.append(len(captured))
            totals.append(
                data["summary"]["net_worth"]
                if url == "/api/overview"
                else data.get("total", data.get("total_value"))
            )
        return queries, totals

    baseline, totals = get_reports()
    assert totals == [330.0, 330.0, 330.0]
    stock = Instrument.objects.get(kind=Instrument.Kind.STOCK)
    for idx in range(6):
        section = create_section(
            actor,
            name=f"Synthetic stocks {idx}",
            template_key="stocks_only",
            include_in_net_worth=True,
        )
        account = Account.objects.create(
            workspace=actor.workspace,
            section=section,
            name=f"Synthetic brokerage {idx}",
            kind=Account.Kind.STOCKS,
        )
        Transaction.objects.create(
            account=account,
            instrument=stock,
            trade_date=JAN,
            operation_type="buy",
            quantity=1,
            unit_price=50,
            net_amount=50,
            base_net_amount=50,
            currency="EUR",
        )
    expanded, totals = get_reports()
    assert expanded == baseline
    assert totals == [660.0, 660.0, 660.0]


@pytest.mark.usefixtures("snapshot_context", "portfolio_context")
def test_legacy_summary_update_still_applies_with_unused_sources_after_backfill(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    backfill_workspace_sections(user.memberships.get().workspace)
    changed = client.patch(
        "/api/auth/preferences",
        {"summary_sources": ["stocks", "manual_assets"]},
        format="json",
    )
    assert changed.status_code == 200
    assert changed.json()["overview_section_ids"] == []
    assert changed.json()["overview_include_manual_assets"] is True
    assert changed.json()["overview_preference_scope"] == "personal"
    assert client.get("/api/summary").json()["net_worth"] == 100


REPORTS = (
    ("/api/overview", "net_worth"),
    ("/api/portfolio-analysis", "total"),
    ("/api/fx-rates/exposure", "total_value"),
)


def _assert_report_totals(
    client: APIClient, expected: float, *, portfolio: float | None = None
) -> None:
    for path, key in REPORTS:
        response = client.get(path)
        assert response.status_code == 200, response.data
        data = response.json()
        total = portfolio if key == "total" and portfolio is not None else expected
        assert data.get("summary", data)[key] == total, path


def test_first_section_preserves_unplaced_balances_and_excludes_archived_placements(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    account = Account.objects.create(
        workspace=workspace, kind=Account.Kind.SAVINGS, name="Unplaced"
    )
    _balance(account, "100")
    assert client.get("/api/summary").json()["net_worth"] == 100
    assert client.get("/api/fx-rates/exposure").json()["total_value"] == 100

    _section(client, "real_estate_crowdfunding")
    _assert_report_totals(client, 100, portfolio=0)
    assert client.get("/api/summary").json()["total_liquid"] == 100

    savings = _section(client, "savings", include_in_portfolio=True)
    placed = Account.objects.create(
        workspace=workspace, kind=Account.Kind.SAVINGS, section_id=savings["id"], name="Placed"
    )
    _balance(placed, "250")
    donor = Workspace.objects.create(name="Synthetic donor", slug="unplaced-balance-donor")
    shared = Account.objects.create(workspace=donor, kind=Account.Kind.SAVINGS, name="Shared")
    _balance(shared, "15")
    grant = AssetShare.objects.create(target=workspace, account=shared)
    _assert_report_totals(client, 365, portfolio=250)

    grant.target_section_id = savings["id"]
    grant.save(update_fields=["target_section"])
    assert (
        client.patch(f"{SECTIONS}/{savings['id']}", {"archived": True}, format="json").status_code
        == 200
    )
    _assert_report_totals(client, 100, portfolio=0)


def test_empty_first_section_does_not_double_count_unplaced_manual_investment(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    manual = Account.objects.create(
        workspace=workspace, kind=Account.Kind.MANUAL_INVESTMENT, name="Unplaced investment"
    )
    _balance(manual, "100")
    stocks = Account.objects.create(
        workspace=workspace, kind=Account.Kind.STOCKS, name="Unplaced brokerage"
    )
    _usd_stock("SYNTH-DOUBLE-COUNT", stocks)
    FxRate.objects.create(
        quote_currency="USD",
        base_currency="EUR",
        rate_date=FEB,
        rate=Decimal("1"),
        source="synthetic-fx",
    )

    def assert_traded_value() -> None:
        assert client.get("/api/portfolio-analysis").json()["total"] == 100
        exposure = client.get("/api/fx-rates/exposure").json()
        assert exposure["total_value"] == 100
        assert exposure["foreign_value"] == 100

    assert_traded_value()
    _section(client, "savings")
    assert_traded_value()

    stocks.archived_at = timezone.now()
    stocks.save(update_fields=["archived_at"])
    assert client.get("/api/portfolio-analysis").json()["total"] == 0
    exposure = client.get("/api/fx-rates/exposure").json()
    assert exposure["total_value"] == 100
    assert exposure["foreign_value"] == 0


def test_unplaced_legacy_trades_and_projects_contribute_after_sections_exist(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    _section(client, "savings")
    donor = Workspace.objects.create(name="Synthetic donor", slug="unplaced-trades-projects-donor")
    account = Account.objects.create(
        workspace=donor, kind=Account.Kind.STOCKS, name="Unplaced stock"
    )
    AssetShare.objects.create(target=workspace, account=account)
    _usd_stock("SYNTH-UNPLACED", account)
    WorkspaceFxOverride.objects.create(
        workspace=donor,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=FEB,
        rate=Decimal("0.8"),
    )
    project = RealEstateInvestment.objects.create(
        workspace=donor, name="Unplaced project", start_date=JAN
    )
    RealEstateCashFlow.objects.create(
        investment=project, amount=20, effective_date=JAN, flow_type="contribution"
    )
    AssetShare.objects.create(target=workspace, real_estate=project)
    response = client.patch(
        "/api/auth/preferences", {"summary_sources": ["stocks", "crowdfunding"]}, format="json"
    )
    assert response.status_code == 200
    _assert_report_totals(client, 100)
    breakdown = client.get("/api/overview").json()["history"][-1]["source_totals"]
    assert {key: breakdown[key] for key in ("stocks", "crowdfunding")} == {
        "stocks": 80,
        "crowdfunding": 20,
    }


def test_section_creation_binds_resources_to_requested_section(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    retired = _section(client, "savings")
    assert (
        client.patch(f"{SECTIONS}/{retired['id']}", {"archived": True}, format="json").status_code
        == 200
    )
    savings = _section(client, "savings")
    equities = _section(client, "stocks_etfs")
    projects = _section(client, "real_estate_crowdfunding")

    for section_id, payload in (
        (savings["id"], {"name": "Synthetic savings"}),
        (equities["id"], {"name": "Synthetic equity", "importer_slug": "manual"}),
    ):
        response = client.post(f"{SECTIONS}/{section_id}/accounts", payload, format="json")
        assert response.status_code == 201, response.data
        account = Account.objects.get(workspace=workspace, pk=response.json()["id"])
        assert str(account.section_id) == section_id
    project = client.post(
        f"{SECTIONS}/{projects['id']}/projects",
        {"name": "Synthetic project", "start_date": JAN.isoformat(), "initial_capital": "15"},
        format="json",
    )
    assert project.status_code == 201, project.data
    assert (
        str(RealEstateInvestment.objects.get(pk=project.json()["id"]).section_id) == projects["id"]
    )


def test_section_savings_creation_updates_overview_with_section_preference(
    api_session: tuple[APIClient, User],
) -> None:
    client, _user = api_session
    savings = _section(client, "savings")
    _section(client, "checking_liquidity")
    saved = client.patch(
        "/api/auth/preferences",
        {"overview_section_ids": [savings["id"]], "overview_include_manual_assets": False},
        format="json",
    )
    assert saved.status_code == 200, saved.data

    created = client.post(
        f"{SECTIONS}/{savings['id']}/accounts", {"name": "Synthetic savings"}, format="json"
    )
    assert created.status_code == 201, created.data
    account_id = created.json()["id"]
    snapshot = client.post(
        f"{SECTIONS}/{savings['id']}/history",
        {"account_id": account_id, "date": JAN.isoformat(), "value": 100},
        format="json",
    )
    assert snapshot.status_code == 201, snapshot.data

    summary = client.get("/api/overview").json()["summary"]
    assert summary["overview_section_ids"] == [savings["id"]]
    assert summary["net_worth"] == 100
    assert str(Account.objects.get(pk=account_id).section_id) == savings["id"]


def test_reports_use_latest_convertible_snapshot(
    api_session: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = api_session
    section = _section(client, "savings", include_in_portfolio=True)
    account = Account.objects.create(
        workspace=user.memberships.get().workspace,
        kind=Account.Kind.SAVINGS,
        name="Synthetic savings",
        section_id=section["id"],
    )
    _balance(account, "80")
    AccountSnapshot.objects.create(account=account, date=FEB, currency="USD", value=100)

    def unavailable(*args: object, **kwargs: object) -> Never:
        raise CurrencyConversionError("Synthetic missing FX rate")

    monkeypatch.setattr("apps.market_data.fx._fetch_pair_rate", unavailable)
    _assert_report_totals(client, 80)
    assert client.get("/api/fx-rates/exposure").json()["foreign_value"] == 0


def test_shared_snapshot_converts_all_missing_base_amounts_in_owner_workspace(
    api_session: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    section = _section(client, "savings", include_in_portfolio=True)
    donor = Workspace.objects.create(name="Synthetic donor", slug="snapshot-fx-donor")
    shared = Account.objects.create(
        workspace=donor, kind=Account.Kind.SAVINGS, name="Shared USD balance", currency="USD"
    )
    AssetShare.objects.create(target=workspace, account=shared, target_section_id=section["id"])
    snapshot = AccountSnapshot.objects.create(
        account=shared,
        date=JAN,
        currency="USD",
        value=100,
        contribution=75,
        earnings=10,
    )
    donor_fx = WorkspaceFxOverride.objects.create(
        workspace=donor,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=JAN,
        rate=Decimal("0.8"),
    )
    WorkspaceFxOverride.objects.create(
        workspace=workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=JAN,
        rate=Decimal("0.5"),
    )
    _assert_report_totals(client, 80)
    overview = client.get("/api/overview").json()
    assert overview["history"][-1]["source_contributions"]["savings"] == 60
    assert overview["history"][-1]["ahorro_intereses"] == 8
    assert overview["summary"]["total_interest"] == 8

    def unavailable(*args: object, **kwargs: object) -> Never:
        raise CurrencyConversionError("Synthetic missing FX rate")

    donor_fx.delete()
    monkeypatch.setattr("apps.market_data.fx._fetch_pair_rate", unavailable)
    _assert_report_totals(client, 0)
    # Stored base values remain available even if other fields cannot be converted.
    AccountSnapshot.objects.filter(pk=snapshot.pk).update(base_value=80)
    _assert_report_totals(client, 80)


def _usd_stock(ticker: str, *accounts: Account) -> Instrument:
    instrument = Instrument.objects.create(
        kind=Instrument.Kind.STOCK, name=f"Synthetic {ticker}", quote_currency="USD"
    )
    InstrumentIdentifier.objects.create(instrument=instrument, value=ticker, scheme="isin")
    for account in accounts:
        Transaction.objects.create(
            account=account,
            instrument=instrument,
            trade_date=JAN,
            operation_type="buy",
            quantity=1,
            unit_price=10,
            net_amount=10,
            base_net_amount=10,
            currency="EUR",
        )
    MarketPrice.objects.create(
        instrument=instrument,
        quoted_at=datetime(2026, 2, 28, 12, tzinfo=UTC),
        close=100,
        granularity=MarketPrice.Granularity.SPOT,
        currency="USD",
    )
    return instrument


@pytest.mark.parametrize("sectioned", [False, True])
def test_report_market_scope_excludes_archived_and_unselected_accounts(
    api_session: tuple[APIClient, User],
    sectioned: bool,
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    if sectioned:
        section = _section(client, "stocks_only", include_in_net_worth=True)
        other = _section(
            client, "stocks_only", include_in_net_worth=False, include_in_portfolio=False
        )
    else:
        response = client.patch(
            "/api/auth/preferences", {"summary_sources": ["stocks"]}, format="json"
        )
        assert response.status_code == 200
    local = Account.objects.create(
        workspace=workspace,
        kind=Account.Kind.STOCKS,
        name="Local",
        section_id=section["id"] if sectioned else None,
    )
    donor = Workspace.objects.create(name="Synthetic donor", slug="conflicting-fx-donor")
    shared = Account.objects.create(
        workspace=donor, kind=Account.Kind.STOCKS, name="Shared", archived_at=timezone.now()
    )
    grant = AssetShare.objects.create(target=workspace, account=shared)
    _usd_stock("SYNTH-CONFLICT", local, shared)
    for owner, rate in ((workspace, "0.8"), (donor, "0.5")):
        WorkspaceFxOverride.objects.create(
            workspace=owner,
            quote_currency="USD",
            base_currency="EUR",
            rate_date=FEB,
            rate=Decimal(rate),
        )
    _assert_report_totals(client, 80)

    shared.archived_at = None
    shared.save(update_fields=["archived_at"])
    if sectioned:
        grant.target_section_id = other["id"]
        grant.save(update_fields=["target_section"])
        assert client.get("/api/overview").json()["summary"]["net_worth"] == 80
        assert client.get("/api/portfolio-analysis").json()["total"] == 80
        assert client.get("/api/fx-rates/exposure").status_code == 400
        assert (
            client.patch(f"{SECTIONS}/{other['id']}", {"archived": True}, format="json").status_code
            == 200
        )
        _assert_report_totals(client, 80)
        grant.target_section_id = section["id"]
        grant.save(update_fields=["target_section"])
    for path, _key in REPORTS:
        response = client.get(path)
        assert response.status_code == 400, response.data
        assert "error" in response.json()


def test_zero_section_reports_respect_personal_manual_asset_flags(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    ManualAsset.objects.create(
        workspace=workspace, name="Synthetic manual asset", value=25, valued_at=JAN
    )
    assert not workspace.sections.exists()
    assert client.get("/api/summary").json()["net_worth"] == 0
    assert client.get("/api/portfolio-analysis").json()["total"] == 25
    response = client.patch(
        "/api/auth/preferences",
        {"overview_include_manual_assets": True, "portfolio_include_manual_assets": False},
        format="json",
    )
    assert response.status_code == 200, response.data
    summary = client.get("/api/summary").json()
    assert summary["net_worth"] == 25
    assert summary["summary_sources"] == [
        "savings",
        "manual_investments",
        "crowdfunding",
        "manual_assets",
    ]
    assert client.get("/api/portfolio-analysis").json()["items"] == []


def test_outgoing_share_hides_section_after_target_membership_ends(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    target = Workspace.objects.create(name="Synthetic target", slug="left-target")
    target_client = _member(target, "owner")
    membership = WorkspaceMembership.objects.create(workspace=target, user=user, role="editor")
    section = _section(target_client, "savings")
    account = Account.objects.create(workspace=workspace, kind=Account.Kind.SAVINGS, name="Shared")
    endpoint = "/api/workspaces/shares"
    response = client.post(
        endpoint,
        {
            "kind": "account",
            "resource_id": str(account.pk),
            "target_id": str(target.pk),
            "target_section_id": section["id"],
            "access": "read",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert client.get(endpoint).json()["outgoing"][0]["target_section_name"] == section["name"]
    assert (
        client.put(
            "/api/workspaces/current", {"workspace_id": str(target.pk)}, format="json"
        ).status_code
        == 200
    )
    assert client.delete(f"/api/workspaces/members/{membership.pk}").status_code == 200

    renamed = "Synthetic private section name"
    assert (
        target_client.patch(
            f"{SECTIONS}/{section['id']}", {"name": renamed}, format="json"
        ).status_code
        == 200
    )
    outgoing = client.get(endpoint).json()["outgoing"]
    assert len(outgoing) == 1
    assert outgoing[0]["id"] == response.json()["id"]
    assert outgoing[0]["target_section_id"] is None
    assert outgoing[0]["target_section_name"] is None
    assert client.delete(f"{endpoint}/{outgoing[0]['id']}").status_code == 204


@pytest.mark.parametrize("sectioned", [False, True])
def test_report_query_count_is_constant_across_same_date_foreign_quotes(
    api_session: tuple[APIClient, User],
    sectioned: bool,
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    section_id = None
    if sectioned:
        section_id = _section(client, "stocks_only", include_in_net_worth=True)["id"]
    else:
        assert (
            client.patch(
                "/api/auth/preferences", {"summary_sources": ["stocks"]}, format="json"
            ).status_code
            == 200
        )
    local = Account.objects.create(
        workspace=workspace, kind=Account.Kind.STOCKS, name="Local", section_id=section_id
    )
    donor = Workspace.objects.create(name="Synthetic donor", slug="quote-scaling-donor")
    shared = Account.objects.create(workspace=donor, kind=Account.Kind.STOCKS, name="Shared")
    AssetShare.objects.create(target=workspace, account=shared, target_section_id=section_id)
    for owner in (workspace, donor):
        WorkspaceFxOverride.objects.create(
            workspace=owner,
            quote_currency="USD",
            base_currency="EUR",
            rate_date=FEB,
            rate=Decimal("0.8"),
        )

    def add_quote(index: int) -> None:
        instrument = _usd_stock(f"SYNTH-SCALING-{index}", local, shared)
        for owner in (workspace, donor):
            WorkspaceMarketPriceOverride.objects.create(
                workspace=owner,
                instrument=instrument,
                quoted_at=datetime(2026, 2, 28, 12, tzinfo=UTC),
                close=100,
                currency="USD",
            )
            StockSplit.objects.create(
                workspace=owner, instrument=instrument, effective_date=FEB, ratio=2
            )

    def report_queries(quote_count: int) -> dict[str, int]:
        queries = {}
        for path, key in REPORTS:
            with CaptureQueriesContext(connection) as captured:
                response = client.get(path)
            assert response.status_code == 200, response.data
            data = response.json()
            assert data.get("summary", data)[key] == 320 * quote_count
            queries[path] = len(captured)
        with CaptureQueriesContext(connection) as captured:
            assert (
                len(list(visible_market_rows_for_workspace(workspace, StockSplit))) == quote_count
            )
        queries["market splits"] = len(captured)
        return queries

    add_quote(0)
    initial = report_queries(1)
    for index in range(1, 5):
        add_quote(index)
    assert report_queries(5) == initial


@pytest.mark.parametrize("field", ["overview_section_ids", "portfolio_section_ids", "unknown"])
def test_installation_preferences_reject_unknown_and_workspace_keys(
    api_session: tuple[APIClient, User],
    field: str,
) -> None:
    client, user = api_session
    user.role = User.Role.ADMIN
    user.save(update_fields=["role"])
    endpoint = "/api/installation/preferences"
    before = client.get(endpoint).json()
    rejected = client.patch(endpoint, {field: [], "default_language": "en"}, format="json")
    assert rejected.status_code == 400, rejected.data
    assert client.get(endpoint).json() == before


def test_section_and_preference_errors_match_openapi(
    api_session: tuple[APIClient, User],
) -> None:
    client, _user = api_session
    invalid = client.post(SECTIONS, {"unknown": True}, format="json")
    assert invalid.status_code == 400
    assert isinstance(invalid.json()["non_field_errors"], list)
    header = {"X-Workspace-ID": str(uuid4())}
    assert client.get(SECTIONS, headers=header).status_code == 409
    assert (
        client.patch(
            "/api/auth/preferences",
            {"overview_include_manual_assets": True},
            headers=header,
            format="json",
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/workspaces/shares",
            {
                "kind": "account",
                "resource_id": str(uuid4()),
                "target_id": str(uuid4()),
                "access": "read",
            },
            format="json",
        ).status_code
        == 404
    )


def test_shares_expose_traded_account_requirements_without_n_plus_one(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    personal = user.memberships.get().workspace
    shared = Workspace.objects.create(name="Classic shared", slug=f"classic-{uuid4().hex[:8]}")
    shared_membership = WorkspaceMembership.objects.create(
        user=user, workspace=shared, role="owner"
    )
    funds_section = create_section(shared_membership, template_key="funds")
    stocks_section = create_section(shared_membership, template_key="stocks_etfs")
    crypto_section = create_section(shared_membership, template_key="crypto")

    savings_account = Account.objects.create(
        workspace=personal, name="Savings", kind=Account.Kind.SAVINGS
    )
    stocks_account = Account.objects.create(
        workspace=personal,
        name="Stocks broker",
        kind=Account.Kind.STOCKS,
        importer_slug="trade_republic",
    )
    crypto_account = Account.objects.create(
        workspace=personal,
        name="Crypto exchange",
        kind=Account.Kind.CRYPTO,
        importer_slug="kraken_spot",
    )
    unavailable_account = Account.objects.create(
        workspace=personal,
        name="Broken importer broker",
        kind=Account.Kind.FUNDS,
        importer_slug="nonexistent_importer_slug",
    )

    etf = Instrument.objects.create(
        kind=Instrument.Kind.ETF, name="Synthetic ETF", quote_currency="EUR"
    )
    Transaction.objects.create(
        account=stocks_account,
        instrument=etf,
        trade_date=JAN,
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("2"),
        unit_price=Decimal("50"),
        net_amount=Decimal("100"),
        currency="EUR",
    )

    # Incompatible target section rejected by backend
    rejected = client.post(
        "/api/workspaces/shares",
        {
            "kind": "account",
            "resource_id": str(stocks_account.pk),
            "target_id": str(shared.pk),
            "target_section_id": str(funds_section.pk),
            "access": "read",
        },
        format="json",
    )
    assert rejected.status_code == 400

    # Compatible shares succeed and include requirements on POST response
    shared_stocks = client.post(
        "/api/workspaces/shares",
        {
            "kind": "account",
            "resource_id": str(stocks_account.pk),
            "target_id": str(shared.pk),
            "target_section_id": str(stocks_section.pk),
            "access": "read",
        },
        format="json",
    )
    assert shared_stocks.status_code == 201, shared_stocks.data
    assert shared_stocks.json()["required_instrument_kinds"] == ["etf", "stock"]
    assert shared_stocks.json()["has_unavailable_importer"] is False

    shared_crypto = client.post(
        "/api/workspaces/shares",
        {
            "kind": "account",
            "resource_id": str(crypto_account.pk),
            "target_id": str(shared.pk),
            "target_section_id": str(crypto_section.pk),
            "access": "read",
        },
        format="json",
    )
    assert shared_crypto.status_code == 201, shared_crypto.data
    assert shared_crypto.json()["required_instrument_kinds"] == ["crypto"]
    assert shared_crypto.json()["has_unavailable_importer"] is False

    # Switch to shared workspace so both incoming and outgoing are populated
    assert (
        client.put(
            "/api/workspaces/current", {"workspace_id": str(shared.pk)}, format="json"
        ).status_code
        == 200
    )

    with CaptureQueriesContext(connection) as first_queries:
        response = client.get("/api/workspaces/shares")
    assert response.status_code == 200
    payload = response.json()

    resources_by_id = {row["id"]: row for row in payload["resources"]}
    assert resources_by_id[str(savings_account.pk)]["required_instrument_kinds"] == []
    assert resources_by_id[str(savings_account.pk)]["has_unavailable_importer"] is False
    assert resources_by_id[str(stocks_account.pk)]["required_instrument_kinds"] == [
        "etf",
        "stock",
    ]
    assert resources_by_id[str(stocks_account.pk)]["has_unavailable_importer"] is False
    assert resources_by_id[str(crypto_account.pk)]["required_instrument_kinds"] == ["crypto"]
    assert resources_by_id[str(crypto_account.pk)]["has_unavailable_importer"] is False
    assert resources_by_id[str(unavailable_account.pk)]["required_instrument_kinds"] == []
    assert resources_by_id[str(unavailable_account.pk)]["has_unavailable_importer"] is True

    for bucket in ("outgoing", "incoming"):
        rows = {row["resource_id"]: row for row in payload[bucket]}
        assert rows[str(stocks_account.pk)]["required_instrument_kinds"] == ["etf", "stock"]
        assert rows[str(stocks_account.pk)]["has_unavailable_importer"] is False
        assert rows[str(crypto_account.pk)]["required_instrument_kinds"] == ["crypto"]
        assert rows[str(crypto_account.pk)]["has_unavailable_importer"] is False

    # Adding more traded accounts must not increase SQL query count (batch query, no N+1)
    fund = Instrument.objects.create(
        kind=Instrument.Kind.FUND, name="Synthetic Fund", quote_currency="EUR"
    )
    for idx in range(5):
        extra = Account.objects.create(
            workspace=personal,
            name=f"Extra traded {idx}",
            kind=Account.Kind.FUNDS,
        )
        Transaction.objects.create(
            account=extra,
            instrument=fund,
            trade_date=JAN,
            operation_type=Transaction.OperationType.BUY,
            quantity=Decimal("1"),
            unit_price=Decimal("10"),
            net_amount=Decimal("10"),
            currency="EUR",
        )
    with CaptureQueriesContext(connection) as second_queries:
        second_response = client.get("/api/workspaces/shares")
    assert second_response.status_code == 200
    assert len(second_queries) == len(first_queries)


def test_session_needs_onboarding_reflects_workspace_state(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session

    def make_workspace(label: str) -> tuple[Workspace, WorkspaceMembership]:
        ws = Workspace.objects.create(name=label, slug=f"{label}-{uuid4().hex[:8]}")
        membership = WorkspaceMembership.objects.create(user=user, workspace=ws, role="owner")
        assert (
            client.put(
                "/api/workspaces/current", {"workspace_id": str(ws.pk)}, format="json"
            ).status_code
            == 200
        )
        return ws, membership

    # 1. Truly empty workspace -> needs_onboarding=True
    empty_ws, _ = make_workspace("empty")
    me = client.get("/api/auth/me").json()
    assert me["active_workspace_id"] == str(empty_ws.pk)
    assert me["sections"] == []
    assert me["needs_onboarding"] is True

    # 2. Archived-only workspace -> sections=[] in payload, but needs_onboarding=False
    _archived_ws, archived_membership = make_workspace("archived-only")
    section = create_section(archived_membership, template_key="savings")
    section.archived_at = timezone.now()
    section.save(update_fields=["archived_at", "updated_at"])
    me = client.get("/api/auth/me").json()
    assert me["sections"] == []
    assert me["needs_onboarding"] is False

    # 3. Workspace with excluded manual asset -> needs_onboarding=False
    manual_ws, _ = make_workspace("manual-only")
    ManualAsset.objects.create(
        workspace=manual_ws,
        name="Excluded manual asset",
        asset_class="Other",
        value=Decimal("500"),
        currency="EUR",
        valued_at=JAN,
    )
    assert client.get("/api/auth/me").json()["needs_onboarding"] is False

    # 4. Workspace with unplaced funds account -> needs_onboarding=False
    unplaced_ws, _ = make_workspace("unplaced-funds")
    Account.objects.create(
        workspace=unplaced_ws,
        name="Unplaced fund account",
        kind=Account.Kind.FUNDS,
        section=None,
    )
    assert client.get("/api/auth/me").json()["needs_onboarding"] is False

    # 5. Workspace with incoming share only -> needs_onboarding=False
    donor_ws, _ = make_workspace("donor")
    donor_account = Account.objects.create(
        workspace=donor_ws, name="Donor savings", kind=Account.Kind.SAVINGS
    )
    shared_ws, _ = make_workspace("incoming-only")
    AssetShare.objects.create(target=shared_ws, account=donor_account, access="read")
    assert client.get("/api/auth/me").json()["needs_onboarding"] is False


def test_portfolio_analysis_overview_scope_matches_overview_and_tags_buckets(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    savings = _section(client, "savings", include_in_net_worth=True, include_in_portfolio=False)
    crowdfunding = _section(
        client, "real_estate_crowdfunding", include_in_net_worth=True, include_in_portfolio=True
    )
    excluded = _section(client, "deposits", include_in_net_worth=False, include_in_portfolio=True)

    savings_account = Account.objects.create(
        workspace=workspace,
        section_id=savings["id"],
        name="Synthetic liquid reserve",
        kind=Account.Kind.SAVINGS,
    )
    _balance(savings_account, "1200.00")

    excluded_account = Account.objects.create(
        workspace=workspace,
        section_id=excluded["id"],
        name="Synthetic excluded deposit",
        kind=Account.Kind.SAVINGS,
    )
    _balance(excluded_account, "500.00")

    assert (
        client.post(
            f"{SECTIONS}/{crowdfunding['id']}/projects",
            {
                "name": "Synthetic build",
                "platform": "Synthetic Crowd",
                "initial_capital": 800,
                "start_date": "2026-01-10",
                "status": "active",
            },
            format="json",
        ).status_code
        == 201
    )
    ManualAsset.objects.create(
        workspace=workspace,
        name="Synthetic bullion",
        asset_class="Other",
        value=Decimal("300.00"),
        currency="EUR",
        valued_at=JAN,
    )

    # Enable manual assets in overview preferences
    assert (
        client.patch(
            "/api/auth/preferences",
            {
                "overview_section_ids": [savings["id"], crowdfunding["id"]],
                "overview_include_manual_assets": True,
            },
            format="json",
        ).status_code
        == 200
    )

    overview = client.get("/api/overview").json()
    unified = client.get("/api/portfolio-analysis?scope=overview").json()
    legacy = client.get("/api/portfolio-analysis").json()

    assert unified["total"] == overview["summary"]["net_worth"] == 2300.0
    buckets_by_name = {item["nombre"]: item["patrimony_bucket"] for item in unified["items"]}
    assert buckets_by_name == {
        "Synthetic liquid reserve": "liquid",
        "Synthetic build": "invested",
        "Synthetic bullion": "invested",
    }
    # Default scope without query param remains backwards compatible
    assert legacy["total"] == 1600.0
    assert {item["nombre"] for item in legacy["items"]} == {
        "Synthetic excluded deposit",
        "Synthetic build",
        "Synthetic bullion",
    }
