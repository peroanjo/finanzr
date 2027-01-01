"""Contracts for the section-scoped cash-flow projects engine."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
import yaml
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.common.models import InstallationSettings
from apps.real_estate.models import RealEstateCashFlow, RealEstateInvestment
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership, WorkspaceSection
from django.db import connection
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

SECTION_PROJECTS = "/api/sections/{section_id}/projects"


@pytest.fixture
def section(api_session: tuple[APIClient, User]) -> WorkspaceSection:
    _, user = api_session
    return make_section(user.memberships.get().workspace)


def make_section(
    workspace: Workspace,
    slug: str = "crowdfunding-projects",
    **fields: Any,
) -> WorkspaceSection:
    return WorkspaceSection.objects.create(
        workspace=workspace,
        slug=slug,
        name="Synthetic projects",
        **{"engine": "cashflow_projects", "patrimony_bucket": "invested", **fields},
    )


def projects_url(section: WorkspaceSection) -> str:
    return SECTION_PROJECTS.format(section_id=section.pk)


def project_payload(**fields: Any) -> dict[str, Any]:
    return {
        "name": "Synthetic development",
        "platform": "Synthetic platform",
        "status": "active",
        "initial_capital": "1500.00000000",
        "new_capital": "1000.00000000",
        "expected_profit": "180.00000000",
        "expected_irr_percent": "12.5",
        "expected_term_months": 18,
        "start_date": "2026-01-15",
        "maturity_date": "2027-07-15",
        "origin": "Synthetic reinvestment",
        **fields,
    }


def create_project(client: APIClient, section: WorkspaceSection, **fields: Any) -> dict[str, Any]:
    response = client.post(projects_url(section), project_payload(**fields), format="json")
    assert response.status_code == 201, response.data
    return dict(response.json())


def test_owned_project_and_cashflow_crud(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    other = make_section(section.workspace, "other-projects")
    created = create_project(
        client,
        section,
        movements=[
            {
                "flow_type": "capital_return",
                "effective_date": "2026-06-15",
                "amount": "500.12345678",
                "note": "Partial repayment",
            },
            {
                "flow_type": "profit",
                "effective_date": "2026-06-15",
                "amount": "45.50000000",
                "note": "Coupon",
            },
        ],
    )
    assert created == {
        "id": created["id"],
        "section_id": str(section.pk),
        "name": "Synthetic development",
        "platform": "Synthetic platform",
        "status": "active",
        "initial_capital": 1500.0,
        "new_capital": 1000.0,
        "returned_capital": pytest.approx(500.12345678),
        "realized_profit": 45.5,
        "net_realized_profit": pytest.approx(45.5 * 0.81),
        "expected_profit": 180.0,
        "net_expected_profit": pytest.approx(180.0 * 0.81),
        "expected_irr_percent": 12.5,
        "expected_term_months": 18,
        "start_date": "2026-01-15",
        "maturity_date": "2027-07-15",
        "return_date": "2026-06-15",
        "movements": [
            {
                "id": created["movements"][0]["id"],
                "flow_type": "capital_return",
                "effective_date": "2026-06-15",
                "amount": pytest.approx(500.12345678),
                "note": "Partial repayment",
                "applied_tax_rate": None,
            },
            {
                "id": created["movements"][1]["id"],
                "flow_type": "profit",
                "effective_date": "2026-06-15",
                "amount": 45.5,
                "note": "Coupon",
                "applied_tax_rate": 19.0,
            },
        ],
        "origin": "Synthetic reinvestment",
        "tax_rate": None,
        "effective_default_tax_rate": 19.0,
        "currency": "EUR",
        "workspace_id": str(section.workspace_id),
        "workspace_name": "",
        "is_shared": False,
        "can_edit": True,
        "can_delete": True,
    }
    assert RealEstateCashFlow.objects.get(
        investment_id=created["id"], flow_type=RealEstateCashFlow.FlowType.CAPITAL_RETURN
    ).amount == Decimal("500.12345678")

    # List and detail endpoints match and respect section isolation.
    assert client.get(projects_url(section)).json() == [created]
    assert client.get(f"{projects_url(section)}/{created['id']}").json() == created
    assert client.get(projects_url(other)).json() == []
    assert client.get(f"{projects_url(other)}/{created['id']}").status_code == 404

    detail = f"{projects_url(section)}/{created['id']}"
    for immutable in ("section", "section_id", "workspace", "workspace_id"):
        assert client.patch(detail, {immutable: str(other.pk)}, format="json").status_code == 400
    invalid_return_rate = client.patch(
        detail,
        {
            "movements": [
                {
                    "flow_type": "capital_return",
                    "effective_date": "2026-06-15",
                    "amount": "100",
                    "withholding_rate": "10",
                }
            ]
        },
        format="json",
    )
    assert invalid_return_rate.status_code == 400

    assert client.delete(detail).json() == {"ok": True}
    assert client.get(projects_url(section)).json() == []
    assert client.get(detail).status_code == 404
    assert not RealEstateCashFlow.objects.filter(investment_id=created["id"]).exists()


def test_partial_patch_preserves_omitted_fields_and_cash_flows(
    api_session: tuple[APIClient, User], section: WorkspaceSection, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api_session
    created = create_project(
        client,
        section,
        movements=[
            {
                "flow_type": "capital_return",
                "effective_date": "2026-06-01",
                "amount": "300",
                "note": "First return",
            },
            {
                "flow_type": "profit",
                "effective_date": "2026-06-01",
                "amount": "50",
                "note": "Coupon",
                "withholding_rate": "15.00",
            },
        ],
    )
    detail = f"{projects_url(section)}/{created['id']}"
    flow_ids_before = set(
        RealEstateCashFlow.objects.filter(investment_id=created["id"]).values_list("id", flat=True)
    )

    # Metadata-only PATCH updates only explicit fields and never recreates cash flows.
    renamed = client.patch(detail, {"name": "Renamed development"}, format="json")
    assert renamed.status_code == 200, renamed.data
    assert renamed.json()["name"] == "Renamed development"
    assert renamed.json()["platform"] == "Synthetic platform"
    assert renamed.json()["initial_capital"] == 1500.0
    assert renamed.json()["new_capital"] == 1000.0
    assert renamed.json()["returned_capital"] == 300.0
    assert renamed.json()["movements"][1]["applied_tax_rate"] == 15.0
    flow_ids_after = set(
        RealEstateCashFlow.objects.filter(investment_id=created["id"]).values_list("id", flat=True)
    )
    assert flow_ids_after == flow_ids_before

    # Updating movements preserves capital flows and historical profit withholding rate.
    existing_return, existing_profit = renamed.json()["movements"]
    updated_movements = client.patch(
        detail,
        {
            "movements": [
                {
                    "id": existing_return["id"],
                    "flow_type": "capital_return",
                    "effective_date": "2026-06-01",
                    "amount": "300",
                    "note": "First return",
                },
                {
                    "id": existing_profit["id"],
                    "flow_type": "profit",
                    "effective_date": "2026-06-01",
                    "amount": "50",
                    "note": "Coupon updated note",
                },
                {
                    "flow_type": "profit",
                    "effective_date": "2026-07-01",
                    "amount": "20",
                    "note": "Second coupon",
                },
            ]
        },
        format="json",
    )
    assert updated_movements.status_code == 200, updated_movements.data
    body = updated_movements.json()
    assert body["initial_capital"] == 1500.0
    assert body["new_capital"] == 1000.0
    assert [m["applied_tax_rate"] for m in body["movements"]] == [None, 15.0, 19.0]

    # Explicit update_fields never overwrites section or concurrent updates to untouched fields.
    destination = make_section(section.workspace, "moved-destination")
    original_save: Callable[..., None] = RealEstateInvestment.save

    def stale_save(item: RealEstateInvestment, *args: Any, **kwargs: Any) -> None:
        assert set(kwargs["update_fields"]) == {"name", "updated_at"}
        RealEstateInvestment.objects.filter(pk=item.pk).update(
            section=destination, provider_label="Concurrent platform"
        )
        original_save(item, *args, **kwargs)

    monkeypatch.setattr(RealEstateInvestment, "save", stale_save)
    patched = client.patch(detail, {"name": "Safely patched"}, format="json")
    assert patched.status_code == 200, patched.data
    current = RealEstateInvestment.objects.get(pk=created["id"])
    assert current.section_id == destination.pk
    assert current.name == "Safely patched"
    assert current.provider_label == "Concurrent platform"


def test_withholding_rate_precedence_and_report_parity(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    settings = InstallationSettings.load()
    settings.default_crowdfunding_tax_rate = Decimal("21.50")
    settings.save(update_fields=("default_crowdfunding_tax_rate", "updated_at"))

    inherited_section = make_section(
        workspace,
        "inherited-tax",
        include_in_net_worth=True,
        include_in_portfolio=True,
    )
    section_override = make_section(
        workspace,
        "section-tax",
        config={"terminology_preset": "crowdlending", "default_tax_rate": "15.00"},
        include_in_net_worth=True,
        include_in_portfolio=True,
    )

    # 1. Installation default (21.5%)
    p_install = create_project(
        client,
        inherited_section,
        name="Install default project",
        initial_capital="1000",
        new_capital="1000",
        expected_profit="100",
        movements=[
            {"flow_type": "profit", "effective_date": "2026-02-01", "amount": "100"},
        ],
    )
    assert p_install["effective_default_tax_rate"] == 21.5
    assert p_install["tax_rate"] is None
    assert p_install["net_expected_profit"] == pytest.approx(78.5)
    assert p_install["net_realized_profit"] == pytest.approx(78.5)
    assert p_install["movements"][0]["applied_tax_rate"] == 21.5

    # 2. Owning section default (15.0%) overrides installation default (21.5%)
    p_section = create_project(
        client,
        section_override,
        name="Section default project",
        initial_capital="2000",
        new_capital="2000",
        expected_profit="100",
        movements=[
            {"flow_type": "profit", "effective_date": "2026-02-01", "amount": "100"},
        ],
    )
    assert p_section["effective_default_tax_rate"] == 15.0
    assert p_section["tax_rate"] is None
    assert p_section["net_expected_profit"] == pytest.approx(85.0)
    assert p_section["net_realized_profit"] == pytest.approx(85.0)
    assert p_section["movements"][0]["applied_tax_rate"] == 15.0

    # 3. Project tax_rate (12.0%) overrides owning section default (15.0%)
    # 4. Cash-flow withholding_rate (8.0%) overrides project tax_rate (12.0%)
    p_override = create_project(
        client,
        section_override,
        name="Project and flow override",
        initial_capital="3000",
        new_capital="3000",
        expected_profit="100",
        tax_rate="12.00",
        movements=[
            {"flow_type": "profit", "effective_date": "2026-02-01", "amount": "100"},
            {
                "flow_type": "profit",
                "effective_date": "2026-03-01",
                "amount": "100",
                "withholding_rate": "8.00",
            },
        ],
    )
    assert p_override["effective_default_tax_rate"] == 15.0
    assert p_override["tax_rate"] == 12.0
    assert p_override["net_expected_profit"] == pytest.approx(88.0)
    assert [m["applied_tax_rate"] for m in p_override["movements"]] == [12.0, 8.0]
    assert p_override["net_realized_profit"] == pytest.approx(88.0 + 92.0)

    # Verify fallback when a profit cash flow has withholding_rate=None in DB:
    # must resolve via project -> owning section -> installation.
    RealEstateCashFlow.objects.filter(
        investment_id=p_section["id"], flow_type=RealEstateCashFlow.FlowType.PROFIT
    ).update(withholding_rate=None)
    section_detail = client.get(f"{projects_url(section_override)}/{p_section['id']}").json()
    assert section_detail["net_realized_profit"] == pytest.approx(85.0)
    assert section_detail["movements"][0]["applied_tax_rate"] == 15.0

    reference_by_id = {row["id"]: row for row in real_estate_records_for_workspace(workspace)}
    for project in (p_install, section_detail, p_override):
        reference = reference_by_id[project["id"]]
        assert reference["net_expected_profit"] == pytest.approx(project["net_expected_profit"])
        assert reference["net_realized_profit"] == pytest.approx(project["net_realized_profit"])
        assert [movement["applied_tax_rate"] for movement in reference["movements"]] == [
            movement["applied_tax_rate"] for movement in project["movements"]
        ]

    overview = client.get("/api/overview").json()["summary"]
    assert overview["total_real_estate"] == pytest.approx(6000.0)
    breakdown = {row["section_id"]: row["value"] for row in overview["section_breakdown"]}
    assert breakdown[str(inherited_section.pk)] == pytest.approx(1000.0)
    assert breakdown[str(section_override.pk)] == pytest.approx(5000.0)

    portfolio = client.get("/api/portfolio-analysis").json()
    assert portfolio["total"] == pytest.approx(6000.0)
    portfolio_breakdown = {
        row["section_id"]: row["value"] for row in portfolio["section_breakdown"]
    }
    assert portfolio_breakdown[str(inherited_section.pk)] == pytest.approx(1000.0)
    assert portfolio_breakdown[str(section_override.pk)] == pytest.approx(5000.0)


@pytest.mark.parametrize("role", ["owner", "editor", "viewer"])
def test_workspace_roles(
    role: str, api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    owner, _ = api_session
    project_id = create_project(owner, section)["id"]

    member = User.objects.create_user(email=f"{role}-cashflow@example.test")
    WorkspaceMembership.objects.create(user=member, workspace=section.workspace, role=role)
    client = APIClient()
    client.force_authenticate(member)
    writable = role != "viewer"

    listed = client.get(projects_url(section)).json()
    assert len(listed) == 1
    assert listed[0]["can_edit"] is listed[0]["can_delete"] is writable
    detail = f"{projects_url(section)}/{project_id}"
    assert client.get(detail).status_code == 200
    assert client.post(projects_url(section), project_payload(), format="json").status_code == (
        201 if writable else 403
    )
    assert client.patch(detail, {"name": "Updated by role"}, format="json").status_code == (
        200 if writable else 403
    )
    assert client.delete(detail).status_code == (200 if writable else 403)


def test_shared_project_permissions_owning_section_tax_and_archive_guard(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    section.config = {"terminology_preset": "crowdfunding", "default_tax_rate": "25.00"}
    section.save(update_fields=("config",))

    donor = Workspace.objects.create(name="Synthetic donor", slug="cf-donor")
    donor_section = make_section(
        donor,
        "donor-projects",
        config={"terminology_preset": "projects", "default_tax_rate": "11.00"},
    )
    project = RealEstateInvestment.objects.create(
        workspace=donor,
        section=donor_section,
        name="Shared development",
        provider_label="Donor platform",
        start_date=date(2026, 1, 10),
        expected_profit=Decimal("100"),
        currency="EUR",
    )
    RealEstateCashFlow.objects.create(
        investment=project,
        flow_type=RealEstateCashFlow.FlowType.CONTRIBUTION,
        amount=Decimal("1000"),
        effective_date=date(2026, 1, 10),
        is_external=True,
    )
    share = AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        real_estate=project,
        access=AssetShare.Access.READ,
    )
    detail = f"{projects_url(section)}/{project.pk}"

    # Read-only share: visible with owning section's 11% tax rate (not target's 25%).
    read_row = client.get(detail).json()
    assert read_row["is_shared"] is True
    assert read_row["can_edit"] is False
    assert read_row["can_delete"] is False
    assert read_row["workspace_id"] == str(donor.pk)
    assert read_row["workspace_name"] == "Synthetic donor"
    assert read_row["section_id"] == str(section.pk)
    assert read_row["effective_default_tax_rate"] == 11.0
    assert read_row["net_expected_profit"] == pytest.approx(89.0)
    assert client.patch(detail, {"name": "Blocked"}, format="json").status_code == 403
    assert client.delete(detail).status_code == 403

    # Edit share: PATCH succeeds without altering owning section; DELETE still 403.
    share.access = AssetShare.Access.EDIT
    share.save(update_fields=("access",))
    edit_row = client.get(detail).json()
    assert edit_row["can_edit"] is True
    assert edit_row["can_delete"] is False
    patched = client.patch(detail, {"name": "Updated shared"}, format="json")
    assert patched.status_code == 200, patched.data
    assert patched.json()["name"] == "Updated shared"
    project.refresh_from_db()
    assert project.section_id == donor_section.pk
    assert client.delete(detail).status_code == 403

    # Archiving owning section blocks writes with 409 and sets can_edit=False.
    donor_section.archived_at = timezone.now()
    donor_section.save(update_fields=("archived_at",))
    archived_row = client.get(detail).json()
    assert archived_row["can_edit"] is False
    assert archived_row["can_delete"] is False
    assert client.patch(detail, {"name": "Blocked by archive"}, format="json").status_code == 409


def test_cross_workspace_wrong_engine_and_archived_target_section(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    other_workspace = Workspace.objects.create(name="Other workspace", slug="cf-other-ws")
    foreign_section = make_section(other_workspace, "foreign-projects")
    balance_section = make_section(
        section.workspace,
        "wrong-balance",
        engine="balance_accounts",
        patrimony_bucket="liquid",
    )
    fake_id = uuid4()

    # Cross-workspace 404
    assert client.get(projects_url(foreign_section)).status_code == 404
    assert (
        client.post(projects_url(foreign_section), project_payload(), format="json").status_code
        == 404
    )
    assert client.get(f"{projects_url(foreign_section)}/{fake_id}").status_code == 404
    assert (
        client.patch(f"{projects_url(foreign_section)}/{fake_id}", {}, format="json").status_code
        == 404
    )
    assert client.delete(f"{projects_url(foreign_section)}/{fake_id}").status_code == 404

    # Wrong engine 400
    assert client.get(projects_url(balance_section)).status_code == 400
    assert (
        client.post(projects_url(balance_section), project_payload(), format="json").status_code
        == 400
    )
    assert client.get(f"{projects_url(balance_section)}/{fake_id}").status_code == 400
    assert (
        client.patch(f"{projects_url(balance_section)}/{fake_id}", {}, format="json").status_code
        == 400
    )
    assert client.delete(f"{projects_url(balance_section)}/{fake_id}").status_code == 400

    # Archived target section -> GET allowed with can_edit/can_delete False; writes -> 409
    project_id = create_project(client, section)["id"]
    detail = f"{projects_url(section)}/{project_id}"
    section.archived_at = timezone.now()
    section.save(update_fields=("archived_at",))

    listed = client.get(projects_url(section)).json()
    assert len(listed) == 1
    assert listed[0]["can_edit"] is False
    assert listed[0]["can_delete"] is False
    assert client.get(detail).json()["can_edit"] is False
    assert client.post(projects_url(section), project_payload(), format="json").status_code == 409
    assert client.patch(detail, {"name": "Blocked"}, format="json").status_code == 409
    assert client.delete(detail).status_code == 409


def test_shared_project_write_locks_workspaces_before_project(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(name="Synthetic donor", slug="cf-lock-donor")
    source = make_section(donor, "donor-lock-section")
    item = RealEstateInvestment.objects.create(
        workspace=donor,
        section=source,
        name="Locked shared project",
        start_date=date(2026, 1, 1),
        currency="EUR",
    )
    AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        real_estate=item,
        access=AssetShare.Access.EDIT,
    )
    locks: list[tuple[type[Any], tuple[str, ...]]] = []
    statements: list[tuple[str, tuple[Any, ...]]] = []
    select_for_update = QuerySet.select_for_update

    def trace_lock(queryset: QuerySet[Any], **kwargs: Any) -> QuerySet[Any]:
        locks.append((queryset.model, kwargs.get("of", ())))
        return select_for_update(queryset, **kwargs)

    def trace_query(
        execute: Callable[..., Any], sql: str, params: tuple[Any, ...], many: bool, context: Any
    ) -> Any:
        if " FOR " in sql:
            statements.append((sql, params))
        return execute(sql, params, many, context)

    monkeypatch.setattr(QuerySet, "select_for_update", trace_lock)
    with connection.execute_wrapper(trace_query):
        response = client.patch(
            f"{projects_url(section)}/{item.pk}",
            {"name": "Locked and updated"},
            format="json",
        )
    assert response.status_code == 200, response.data
    assert locks == [(Workspace, ()), (RealEstateInvestment, ("self",))]
    if connection.vendor == "postgresql":
        assert len(statements) == 2
        (workspace_sql, workspace_ids), (project_sql, _) = statements
        assert "ORDER BY 1 ASC FOR NO KEY UPDATE" in workspace_sql
        assert set(map(str, workspace_ids)) == {str(donor.pk), str(section.workspace_id)}
        assert project_sql.endswith(f'FOR UPDATE OF "{RealEstateInvestment._meta.db_table}"')


def test_cashflow_openapi_contract(api_session: tuple[APIClient, User]) -> None:
    client, _ = api_session
    response = client.get("/api/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    paths = schema["paths"]
    components = schema["components"]["schemas"]

    def resolve(node: dict[str, Any]) -> Any:
        return components[node["$ref"].split("/")[-1]]

    collection = SECTION_PROJECTS
    detail = f"{SECTION_PROJECTS}/{{project_id}}"
    assert set(paths[collection]) == {"get", "post"}
    assert set(paths[detail]) == {"get", "patch", "delete"}

    get_list = paths[collection]["get"]
    post_item = paths[collection]["post"]
    get_detail = paths[detail]["get"]
    patch_item = paths[detail]["patch"]
    delete_item = paths[detail]["delete"]

    post_schema = resolve(post_item["requestBody"]["content"]["application/json"]["schema"])
    assert set(post_schema["required"]) == {"name", "start_date", "initial_capital"}
    patch_schema = resolve(patch_item["requestBody"]["content"]["application/json"]["schema"])
    assert "required" not in patch_schema

    assert get_list["responses"]["200"]["content"]["application/json"]["schema"]["items"][
        "$ref"
    ].endswith("/CashflowProjectResponse")
    assert post_item["responses"]["201"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/CashflowProjectResponse"
    )
    assert get_detail["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/CashflowProjectResponse"
    )
    assert patch_item["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/CashflowProjectResponse"
    )
    assert delete_item["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/Ok")

    for op in (post_item, patch_item, delete_item):
        assert {"400", "403", "404", "409"} <= set(op["responses"])

    params = {param["name"]: param["schema"].get("format") for param in patch_item["parameters"]}
    assert params["section_id"] == params["project_id"] == "uuid"

    props = components["CashflowProjectResponse"]["properties"]
    assert {
        "id",
        "section_id",
        "name",
        "platform",
        "status",
        "initial_capital",
        "new_capital",
        "returned_capital",
        "realized_profit",
        "net_realized_profit",
        "expected_profit",
        "net_expected_profit",
        "expected_irr_percent",
        "expected_term_months",
        "start_date",
        "maturity_date",
        "return_date",
        "movements",
        "origin",
        "tax_rate",
        "effective_default_tax_rate",
        "currency",
        "workspace_id",
        "workspace_name",
        "is_shared",
        "can_edit",
        "can_delete",
    } <= set(props)
    assert post_schema["properties"]["expected_term_months"]["maximum"] == 32767
    for numeric_field in (
        "initial_capital",
        "new_capital",
        "returned_capital",
        "realized_profit",
        "net_realized_profit",
        "expected_profit",
        "net_expected_profit",
        "expected_irr_percent",
        "tax_rate",
        "effective_default_tax_rate",
    ):
        assert props[numeric_field]["type"] == "number", numeric_field
    movement_props = resolve(props["movements"]["items"])["properties"]
    for movement_numeric in ("amount", "applied_tax_rate"):
        assert movement_props[movement_numeric]["type"] == "number", movement_numeric


def test_validation_guards_term_bounds_capital_invariant_and_zero_return_withholding(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session

    # P1: expected_term_months above PostgreSQL SMALLINT max returns HTTP 400.
    overflow_post = client.post(
        projects_url(section),
        project_payload(expected_term_months=40000),
        format="json",
    )
    assert overflow_post.status_code == 400
    assert "expected_term_months" in overflow_post.json()["error"]

    # Boundary value 32767 is accepted.
    boundary = create_project(client, section, expected_term_months=32767)
    assert boundary["expected_term_months"] == 32767
    detail = f"{projects_url(section)}/{boundary['id']}"

    overflow_patch = client.patch(detail, {"expected_term_months": 40000}, format="json")
    assert overflow_patch.status_code == 400
    assert "expected_term_months" in overflow_patch.json()["error"]

    # P1: new_capital > initial_capital returns HTTP 400 on POST.
    count_before = RealEstateInvestment.objects.count()
    inflated_post = client.post(
        projects_url(section),
        project_payload(initial_capital="1000", new_capital="1500"),
        format="json",
    )
    assert inflated_post.status_code == 400
    assert "new_capital" in inflated_post.json()
    assert RealEstateInvestment.objects.count() == count_before

    # P1: partial PATCH with new_capital > current initial_capital returns 400
    # without mutating existing capital flows.
    capital_flow_snapshot = list(
        RealEstateCashFlow.objects.filter(investment_id=boundary["id"])
        .order_by("id")
        .values_list("id", "flow_type", "amount")
    )
    inflated_patch = client.patch(detail, {"new_capital": "2000"}, format="json")
    assert inflated_patch.status_code == 400
    assert "new_capital" in inflated_patch.json()
    assert (
        list(
            RealEstateCashFlow.objects.filter(investment_id=boundary["id"])
            .order_by("id")
            .values_list("id", "flow_type", "amount")
        )
        == capital_flow_snapshot
    )
    unchanged = client.get(detail).json()
    assert unchanged["initial_capital"] == 1500.0
    assert unchanged["new_capital"] == 1000.0

    # Nit: withholding_rate on capital_return is rejected even when amount == 0.
    zero_amount_return = client.patch(
        detail,
        {
            "movements": [
                {
                    "flow_type": "capital_return",
                    "effective_date": "2026-06-15",
                    "amount": "0",
                    "withholding_rate": "10",
                }
            ]
        },
        format="json",
    )
    assert zero_amount_return.status_code == 400


def test_zero_percent_withholding_overrides(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    workspace = user.memberships.get().workspace
    settings = InstallationSettings.load()
    settings.default_crowdfunding_tax_rate = Decimal("21.50")
    settings.save(update_fields=("default_crowdfunding_tax_rate", "updated_at"))

    zero_section = make_section(
        workspace,
        "zero-tax-section",
        config={"terminology_preset": "projects", "default_tax_rate": "0.00"},
    )
    taxed_section = make_section(
        workspace,
        "taxed-section",
        config={"terminology_preset": "projects", "default_tax_rate": "15.00"},
    )

    # 1. Section default 0.00% overrides installation default (21.5%).
    p_sec_zero = create_project(
        client,
        zero_section,
        name="Zero section default",
        expected_profit="100",
        movements=[
            {"flow_type": "profit", "effective_date": "2026-03-01", "amount": "50"},
        ],
    )
    assert p_sec_zero["effective_default_tax_rate"] == 0.0
    assert p_sec_zero["tax_rate"] is None
    assert p_sec_zero["net_expected_profit"] == pytest.approx(100.0)
    assert p_sec_zero["net_realized_profit"] == pytest.approx(50.0)
    assert p_sec_zero["movements"][0]["applied_tax_rate"] == 0.0

    # 2. Project tax_rate 0.00% overrides section default (15%).
    p_proj_zero = create_project(
        client,
        taxed_section,
        name="Zero project override",
        expected_profit="100",
        tax_rate="0.00",
        movements=[
            {"flow_type": "profit", "effective_date": "2026-03-01", "amount": "60"},
        ],
    )
    assert p_proj_zero["effective_default_tax_rate"] == 15.0
    assert p_proj_zero["tax_rate"] == 0.0
    assert p_proj_zero["net_expected_profit"] == pytest.approx(100.0)
    assert p_proj_zero["net_realized_profit"] == pytest.approx(60.0)
    assert p_proj_zero["movements"][0]["applied_tax_rate"] == 0.0

    # 3. Movement withholding_rate 0.00% overrides project tax_rate (12%) and persists on PATCH.
    p_mov_zero = create_project(
        client,
        taxed_section,
        name="Zero movement override",
        expected_profit="100",
        tax_rate="12.00",
        movements=[
            {
                "flow_type": "profit",
                "effective_date": "2026-03-01",
                "amount": "80",
                "withholding_rate": "0.00",
                "note": "Tax-exempt bonus",
            },
        ],
    )
    assert p_mov_zero["net_expected_profit"] == pytest.approx(88.0)
    assert p_mov_zero["net_realized_profit"] == pytest.approx(80.0)
    assert p_mov_zero["movements"][0]["applied_tax_rate"] == 0.0

    mov_id = p_mov_zero["movements"][0]["id"]
    patched = client.patch(
        f"{projects_url(taxed_section)}/{p_mov_zero['id']}",
        {
            "movements": [
                {
                    "id": mov_id,
                    "flow_type": "profit",
                    "effective_date": "2026-03-01",
                    "amount": "80",
                    "note": "Updated note keeps 0%",
                },
            ]
        },
        format="json",
    )
    assert patched.status_code == 200, patched.data
    assert patched.json()["movements"][0]["applied_tax_rate"] == 0.0
    assert patched.json()["net_realized_profit"] == pytest.approx(80.0)


def test_replace_movements_caches_default_rate_and_bulk_creates(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.api import section_cashflow_views
    from apps.real_estate.withholding import effective_withholding_rate

    client, _ = api_session
    created = create_project(client, section)
    detail = f"{projects_url(section)}/{created['id']}"

    rate_calls = 0

    def counted_rate(*args: Any, **kwargs: Any) -> Decimal:
        nonlocal rate_calls
        rate_calls += 1
        return effective_withholding_rate(*args, **kwargs)

    monkeypatch.setattr(section_cashflow_views, "effective_withholding_rate", counted_rate)

    inserts: list[str] = []
    cashflow_table = RealEstateCashFlow._meta.db_table

    def trace_inserts(
        execute: Callable[..., Any], sql: str, params: tuple[Any, ...], many: bool, context: Any
    ) -> Any:
        if sql.lstrip().upper().startswith("INSERT") and cashflow_table in sql:
            inserts.append(sql)
        return execute(sql, params, many, context)

    movements = [
        {
            "flow_type": "profit",
            "effective_date": f"2026-0{month}-15",
            "amount": "25.00",
            "note": f"Coupon {month}",
        }
        for month in range(2, 7)
    ]
    with connection.execute_wrapper(trace_inserts):
        response = client.patch(detail, {"movements": movements}, format="json")

    assert response.status_code == 200, response.data
    assert len(response.json()["movements"]) == 5
    assert [m["applied_tax_rate"] for m in response.json()["movements"]] == [19.0] * 5
    assert rate_calls == 1
    assert len(inserts) == 1
