from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from importlib import import_module
from typing import Any

import pytest
from apps.accounts.models import Account
from apps.api import section_account_access, section_cashflow_views, section_traded_views
from apps.common.models import InstallationSettings, PortfolioPreference, SummaryPreference
from apps.common.section_preferences import (
    effective_overview_sections,
    effective_portfolio_sections,
    include_new_section_in_creator_preferences,
    save_overview_section_preference,
    save_portfolio_section_preference,
)
from apps.market_data.models import Instrument, InstrumentIdentifier, WorkspaceInstrument
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership, WorkspaceSection
from apps.workspaces.section_services import (
    SectionArchivedError,
    SectionIncompatibleError,
    SectionNotEmptyError,
    SectionPermissionDenied,
    UnknownTemplateError,
    apply_starter_kit,
    archive_section,
    backfill_workspace_sections,
    create_section,
    delete_section,
    move_account_to_section,
    move_real_estate_to_section,
    reorder_sections,
    unarchive_section,
    update_section,
)
from apps.workspaces.section_templates import (
    SECTION_TEMPLATES,
    STARTER_KITS,
    SectionEngine,
    validate_section_config,
)
from apps.workspaces.services import update_preferences
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import RestrictedError
from django.forms import model_to_dict
from django.test import RequestFactory
from django.utils import timezone
from django.utils.translation import override
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def english_validation_messages() -> Iterator[None]:
    with override("en"):
        yield


def workspace(slug: str) -> Workspace:
    return Workspace.objects.create(name=f"Synthetic {slug}", slug=slug)


@pytest.fixture
def owner() -> WorkspaceMembership:
    return WorkspaceMembership.objects.create(
        workspace=workspace("owner"),
        user=User.objects.create_user(email="section-owner@example.com"),
        role=WorkspaceMembership.Role.OWNER,
    )


def project(workspace: Workspace) -> RealEstateInvestment:
    return RealEstateInvestment.objects.create(
        workspace=workspace, name="Synthetic project", start_date=date(2026, 1, 1)
    )


def balance(workspace: Workspace) -> Account:
    return Account.objects.create(workspace=workspace, name="Synthetic balance", kind="savings")


def test_catalogs_and_validated_configs() -> None:
    assert len(SECTION_TEMPLATES) == 14
    assert set(STARTER_KITS) == {"classic", "simple_saver", "investor", "mixed_investor", "empty"}
    for kit in STARTER_KITS.values():
        assert set(kit.labels) == set(kit.descriptions) == {"en", "es-ES"}
    for template in SECTION_TEMPLATES.values():
        assert set(template.labels) == set(template.descriptions) == {"en", "es-ES"}
        assert validate_section_config(template.engine, dict(template.config)) == template.config
    assert validate_section_config("balance_accounts", {"terminology_preset": "pension"}) == {
        "terminology_preset": "pension",
        "allow_contributions": True,
        "default_subtype": "",
    }
    config = validate_section_config(
        "traded_portfolio", {"allowed_instrument_kinds": ["stock", "stock", "etf"]}
    )
    assert config["allowed_instrument_kinds"] == ["stock", "etf"]
    assert config["enable_transfers"] is False
    assert config["exclude_savebacks"] is False
    assert (
        validate_section_config(
            "traded_portfolio",
            {
                "allowed_instrument_kinds": ["stock"],
                "enable_savebacks": False,
                "exclude_savebacks": True,
            },
        )["exclude_savebacks"]
        is False
    )
    assert (
        validate_section_config(
            "traded_portfolio",
            {
                "allowed_instrument_kinds": ["stock"],
                "enable_savebacks": True,
                "exclude_savebacks": True,
            },
        )["exclude_savebacks"]
        is True
    )
    assert validate_section_config("cashflow_projects", {"default_tax_rate": Decimal("12.34")}) == {
        "terminology_preset": "projects",
        "default_tax_rate": "12.34",
    }


@pytest.mark.parametrize(
    ("engine", "config"),
    [
        ("other", {}),
        ("balance_accounts", []),
        ("balance_accounts", {"unexpected": True}),
        ("balance_accounts", {"terminology_preset": "funds"}),
        ("balance_accounts", {"allow_contributions": 1}),
        ("balance_accounts", {"default_subtype": None}),
        ("traded_portfolio", {}),
        ("traded_portfolio", {"allowed_instrument_kinds": "stock"}),
        ("traded_portfolio", {"allowed_instrument_kinds": ["stock", []]}),
        ("traded_portfolio", {"allowed_instrument_kinds": ["bond"]}),
        ("traded_portfolio", {"allowed_instrument_kinds": ["etf"], "enable_splits": "true"}),
        ("cashflow_projects", {"terminology_preset": "savings"}),
        ("cashflow_projects", {"default_tax_rate": 12}),
        ("cashflow_projects", {"default_tax_rate": "-1"}),
        ("cashflow_projects", {"default_tax_rate": "100.01"}),
        ("cashflow_projects", {"default_tax_rate": "NaN"}),
        ("cashflow_projects", {"default_tax_rate": "Infinity"}),
    ],
)
def test_invalid_configs(engine: str, config: object) -> None:
    with pytest.raises(ValidationError):
        validate_section_config(engine, config)


@pytest.mark.django_db
def test_section_model_and_resource_isolation(owner: WorkspaceMembership) -> None:
    section = WorkspaceSection.objects.create(
        workspace=owner.workspace,
        name="Synthetic savings",
        slug=" Épargne CASH ",
        engine=SectionEngine.BALANCE_ACCOUNTS,
    )
    assert section.slug == "epargne-cash"
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkspaceSection.objects.create(
            workspace=owner.workspace,
            name="Synthetic duplicate",
            slug="epargne-cash",
            engine=SectionEngine.BALANCE_ACCOUNTS,
        )
    other = workspace("other")
    with pytest.raises(ValidationError, match="workspace cannot be changed"):
        section.workspace = other
        section.save()
    section.refresh_from_db()
    with pytest.raises(ValidationError, match="engine cannot be changed"):
        section.engine = SectionEngine.CASHFLOW_PROJECTS
        section.save()
    section.refresh_from_db()
    section.config = {"allow_contributions": "false"}
    with pytest.raises(ValidationError, match="Invalid value type"):
        section.save()

    account = balance(other)
    account.section = section
    with pytest.raises(ValidationError, match="account workspace"):
        account.save()
    investment = project(other)
    investment.section = section
    with pytest.raises(ValidationError, match="project workspace"):
        investment.save()
    investment = project(owner.workspace)
    investment.section = section
    with pytest.raises(ValidationError, match="cash-flow section"):
        investment.save()


@pytest.mark.django_db
def test_tracking_mode_is_derived_and_respects_explicit_intent(owner: WorkspaceMembership) -> None:
    traded = create_section(owner, template_key="funds")
    account = Account.objects.create(
        workspace=owner.workspace, name="Synthetic fund account", kind="funds", section=traded
    )
    assert account.tracking_mode == Account.TrackingMode.TRADED
    with pytest.raises(ValidationError, match="tracking mode"):
        Account.objects.create(
            workspace=owner.workspace,
            name="Synthetic wrong mode",
            kind="funds",
            section=traded,
            tracking_mode=Account.TrackingMode.BALANCE,
        )
    with pytest.raises(ValidationError, match="tracking mode"):
        Account.objects.create(
            workspace=owner.workspace, name="Synthetic savings", kind="savings", section=traded
        )
    legacy = balance(owner.workspace)
    legacy.kind = Account.Kind.STOCKS
    legacy.save(update_fields=("kind",))
    legacy.refresh_from_db()
    assert legacy.tracking_mode == Account.TrackingMode.TRADED


@pytest.mark.django_db
def test_share_target_section_model_and_database_constraints(owner: WorkspaceMembership) -> None:
    target = create_section(owner, template_key="savings")
    traded = create_section(owner, template_key="funds")
    cashflow = create_section(owner, template_key="real_estate_crowdfunding")
    source = workspace("source")
    account = balance(source)
    investment = project(source)
    share = AssetShare.objects.create(
        target=owner.workspace, account=account, target_section=target
    )
    AssetShare.objects.create(
        target=owner.workspace, real_estate=investment, target_section=cashflow
    )
    for wrong in (traded, cashflow):
        share.target_section = wrong
        with pytest.raises(ValidationError, match="shared resource"):
            share.save()
    share.target = source
    share.target_section = target
    with pytest.raises(ValidationError, match="target workspace"):
        share.save()
    manual = ManualAsset.objects.create(
        workspace=source,
        name="Synthetic manual asset",
        value=Decimal("3"),
        valued_at=date(2026, 1, 1),
    )
    manual_share = AssetShare.objects.create(target=owner.workspace, manual_asset=manual)
    manual_share.target_section = target
    with pytest.raises(ValidationError, match="Manual assets"):
        manual_share.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        AssetShare.objects.filter(pk=manual_share.pk).update(target_section=target)
    with pytest.raises(ValidationError, match="shared resource"):
        AssetShare(target=owner.workspace, real_estate=investment, target_section=target).save()


@pytest.mark.django_db
def test_partial_saves_validate_persisted_workspace_and_section(owner: WorkspaceMembership) -> None:
    current, other = owner.workspace, workspace("partial-other")
    liquid = create_section(owner, template_key="savings")
    cashflow = create_section(owner, template_key="real_estate_crowdfunding")
    account = move_account_to_section(owner, balance(current), liquid)
    investment = move_real_estate_to_section(owner, project(current), cashflow)
    share = AssetShare.objects.create(target=current, target_section=liquid, account=balance(other))

    for item in (account, investment):
        original = item.section
        item.workspace = other
        item.section = None
        with pytest.raises(ValidationError, match="workspace"):
            item.save(update_fields=("workspace_id",))

        assert original is not None
        foreign_section = WorkspaceSection.objects.create(
            workspace=other, engine=original.engine, name="Synthetic foreign", slug=original.slug
        )
        item.section = foreign_section
        with pytest.raises(ValidationError, match="workspace"):
            item.save(update_fields=("section",))
        item.refresh_from_db()
        assert item.workspace_id == current.id and item.section_id == original.id

    replacement = Account(pk=account.pk, workspace=other)
    with pytest.raises(ValidationError, match="account workspace"):
        replacement.save(force_update=True, update_fields=("workspace",))

    share.target = other
    share.target_section = None
    with pytest.raises(ValidationError, match="target workspace"):
        share.save(update_fields=("target",))
    share.target_section = other.sections.get(slug=liquid.slug)
    with pytest.raises(ValidationError, match="target workspace"):
        share.save(update_fields=(field for field in ("target_section_id",)))
    share.refresh_from_db()
    assert share.target_id == current.id and share.target_section_id == liquid.id


@pytest.mark.django_db(transaction=True)
def test_postgresql_bulk_updates_enforce_section_workspace(owner: WorkspaceMembership) -> None:
    if connection.vendor != "postgresql":
        pytest.skip("Composite section foreign keys are enforced on PostgreSQL")
    current, other = owner.workspace, workspace("bulk-other")
    liquid = create_section(owner, template_key="savings")
    cashflow = create_section(owner, template_key="real_estate_crowdfunding")
    account = move_account_to_section(owner, balance(current), liquid)
    investment = move_real_estate_to_section(owner, project(current), cashflow)
    share = AssetShare.objects.create(target=current, target_section=liquid, account=balance(other))

    with pytest.raises(IntegrityError, match="account_section_workspace_fk"), transaction.atomic():
        Account.objects.filter(pk=account.pk).update(workspace=other)
    with pytest.raises(IntegrityError, match="project_section_workspace_fk"), transaction.atomic():
        RealEstateInvestment.objects.filter(pk=investment.pk).update(workspace=other)
    with pytest.raises(IntegrityError, match="share_section_workspace_fk"), transaction.atomic():
        AssetShare.objects.filter(pk=share.pk).update(target=other)

    account.refresh_from_db()
    investment.refresh_from_db()
    share.refresh_from_db()
    assert (account.workspace_id, investment.workspace_id, share.target_id) == (current.id,) * 3


@pytest.mark.django_db(transaction=True)
def test_section_restrictions_allow_workspace_cascade(owner: WorkspaceMembership) -> None:
    current, other = owner.workspace, workspace("cascade-source")
    current_id = current.id
    liquid = create_section(owner, template_key="savings")
    cashflow = create_section(owner, template_key="real_estate_crowdfunding")
    incoming = create_section(owner, template_key="savings")
    account = move_account_to_section(owner, balance(current), liquid)
    investment = move_real_estate_to_section(owner, project(current), cashflow)
    external_account = balance(other)
    share = AssetShare.objects.create(
        target=current, account=external_account, target_section=incoming
    )
    for section in (liquid, cashflow, incoming):
        with pytest.raises(RestrictedError):
            section.delete()

    current.delete()
    assert not Workspace.objects.filter(pk=current_id).exists()
    assert not WorkspaceSection.objects.filter(workspace_id=current_id).exists()
    assert not Account.objects.filter(pk=account.pk).exists()
    assert not RealEstateInvestment.objects.filter(pk=investment.pk).exists()
    assert not AssetShare.objects.filter(pk=share.pk).exists()
    assert Account.objects.filter(pk=external_account.pk).exists()


@pytest.mark.django_db
def test_admin_sections_are_view_only_and_placement_is_read_only(
    owner: WorkspaceMembership,
) -> None:
    section = create_section(owner, template_key="savings")
    request = RequestFactory().get("/admin/")
    request.user = User.objects.create_superuser(
        email="section-admin@example.com", password="synthetic-testing-password"
    )
    section_admin = admin.site.get_model_admin(WorkspaceSection)
    assert section_admin.has_view_permission(request, section)
    assert not section_admin.has_add_permission(request)
    assert not section_admin.has_change_permission(request, section)
    assert not section_admin.has_delete_permission(request, section)
    assert {"section", "tracking_mode"} <= set(
        admin.site.get_model_admin(Account).get_readonly_fields(request)
    )
    assert "section" in admin.site.get_model_admin(RealEstateInvestment).get_readonly_fields(
        request
    )


@pytest.mark.django_db
def test_financial_edits_preserve_a_move_made_after_the_resource_was_loaded(
    owner: WorkspaceMembership,
) -> None:
    original = create_section(owner, template_key="funds")
    destination = create_section(owner, template_key="mixed_portfolio")
    account = Account.objects.create(
        workspace=owner.workspace, name="Synthetic account", kind="funds", section=original
    )
    stale_account = Account.objects.get(pk=account.pk)
    move_account_to_section(owner, account, destination)
    fields = section_account_access.update_account_metadata(
        stale_account, {"name": "Synthetic edited account"}
    )
    stale_account.save(update_fields=[*fields, "updated_at"])
    account.refresh_from_db()
    assert account.name == "Synthetic edited account"
    assert account.section_id == destination.id and account.tracking_mode == "traded"

    original = create_section(owner, template_key="real_estate_crowdfunding")
    destination = create_section(owner, template_key="fixed_maturity_projects")
    investment = move_real_estate_to_section(owner, project(owner.workspace), original)
    stale_investment = RealEstateInvestment.objects.get(pk=investment.pk)
    move_real_estate_to_section(owner, investment, destination)
    project_fields = section_cashflow_views._update_project_metadata(
        stale_investment, {"name": "Synthetic edited project"}
    )
    stale_investment.save(update_fields=[*project_fields, "updated_at"])
    investment.refresh_from_db()
    assert investment.name == "Synthetic edited project"
    assert investment.section_id == destination.id


@pytest.mark.django_db
def test_section_patch_preserves_owner_moves_after_loading_resources(
    owner: WorkspaceMembership, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = APIClient()
    client.force_authenticate(user=owner.user)
    account_origin = create_section(owner, template_key="funds")
    account_destination = create_section(owner, template_key="mixed_portfolio")
    account = Account.objects.create(
        workspace=owner.workspace, name="Synthetic account", kind="funds", section=account_origin
    )
    project_origin = create_section(owner, template_key="real_estate_crowdfunding")
    project_destination = create_section(owner, template_key="fixed_maturity_projects")
    investment = move_real_estate_to_section(owner, project(owner.workspace), project_origin)
    edit_account = section_account_access.update_account_metadata
    edit_project = section_cashflow_views._update_project_metadata

    def move_before_account_edit(stale: Account, data: dict[str, Any]) -> list[str]:
        assert stale.section_id == account_origin.pk
        move_account_to_section(owner, account, account_destination)
        return edit_account(stale, data)

    def move_before_project_edit(stale: RealEstateInvestment, data: dict[str, Any]) -> list[str]:
        assert stale.section_id == project_origin.pk
        move_real_estate_to_section(owner, investment, project_destination)
        return edit_project(stale, data)

    monkeypatch.setattr(section_traded_views, "update_account_metadata", move_before_account_edit)
    monkeypatch.setattr(
        section_cashflow_views, "_update_project_metadata", move_before_project_edit
    )

    for path, resource, destination in (
        (f"{account_origin.pk}/accounts/{account.pk}", account, account_destination),
        (f"{project_origin.pk}/projects/{investment.pk}", investment, project_destination),
    ):
        edited = client.patch(f"/api/sections/{path}", {"name": "Synthetic edited"}, format="json")
        assert edited.status_code == 200, edited.json()
        resource.refresh_from_db()
        assert resource.name == "Synthetic edited"
        assert resource.section_id == destination.pk
        stale = client.patch(f"/api/sections/{path}", {"name": "Stale edit"}, format="json")
        assert stale.status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("role", [WorkspaceMembership.Role.EDITOR, WorkspaceMembership.Role.VIEWER])
def test_structure_services_require_owner(owner: WorkspaceMembership, role: str) -> None:
    member = WorkspaceMembership.objects.create(
        workspace=owner.workspace,
        user=User.objects.create_user(email="section-member@example.com"),
        role=role,
    )
    section = create_section(owner, template_key="savings")
    account = balance(owner.workspace)
    investment = project(owner.workspace)
    with pytest.raises(SectionPermissionDenied):
        create_section(member, template_key="savings")
    with pytest.raises(SectionPermissionDenied):
        update_section(member, section, name="Synthetic blocked")
    with pytest.raises(SectionPermissionDenied):
        reorder_sections(member, [section.id])
    with pytest.raises(SectionPermissionDenied):
        archive_section(member, section)
    with pytest.raises(SectionPermissionDenied):
        unarchive_section(member, section)
    with pytest.raises(SectionPermissionDenied):
        delete_section(member, section)
    with pytest.raises(SectionPermissionDenied):
        move_account_to_section(member, account, section)
    with pytest.raises(SectionPermissionDenied):
        move_real_estate_to_section(member, investment, section)
    with pytest.raises(SectionPermissionDenied):
        apply_starter_kit(member, "empty")
    member.role = WorkspaceMembership.Role.OWNER
    with pytest.raises(SectionPermissionDenied):
        create_section(member, template_key="savings")
    section.workspace = workspace("foreign")
    with pytest.raises(SectionPermissionDenied):
        delete_section(owner, section)


@pytest.mark.django_db
def test_section_lifecycle_and_resources(owner: WorkspaceMembership) -> None:
    first = create_section(owner, name="Synthetic liquid", template_key="savings")
    second = create_section(owner, name="Synthetic liquid", template_key="savings")
    assert (first.slug, second.slug) == ("synthetic-liquid", "synthetic-liquid-2")
    assert reorder_sections(owner, [second.id, first.id]) == [second, first]
    with pytest.raises(ValidationError):
        reorder_sections(owner, [second.id, second.id])
    assert update_section(owner, first, name="  Synthetic renamed  ").name == "Synthetic renamed"
    with pytest.raises(SectionIncompatibleError):
        update_section(owner, first, engine=SectionEngine.CASHFLOW_PROJECTS)

    account = balance(owner.workspace)
    archive_section(owner, first)
    with pytest.raises(SectionArchivedError):
        move_account_to_section(owner, account, first)
    assert unarchive_section(owner, first).archived_at is None
    with pytest.raises(SectionIncompatibleError, match="owning workspace"):
        move_account_to_section(owner, balance(workspace("other-owner")), first)
    move_account_to_section(owner, account, first)
    with pytest.raises(SectionNotEmptyError):
        delete_section(owner, first)
    move_account_to_section(owner, account, second)
    delete_section(owner, first)
    assert not WorkspaceSection.objects.filter(pk=first.pk).exists()

    cashflow = create_section(owner, template_key="fixed_maturity_projects")
    investment = project(owner.workspace)
    with pytest.raises(SectionIncompatibleError):
        move_real_estate_to_section(owner, investment, second)
    move_real_estate_to_section(owner, investment, cashflow)
    with pytest.raises(SectionNotEmptyError):
        delete_section(owner, cashflow)
    share_target = create_section(owner, template_key="savings")
    grant = AssetShare.objects.create(
        target=owner.workspace,
        account=balance(workspace("grant-source")),
        target_section=share_target,
    )
    with pytest.raises(SectionNotEmptyError):
        delete_section(owner, share_target)
    grant.delete()
    delete_section(owner, share_target)


@pytest.mark.django_db
def test_traded_move_checks_history_and_importer_separately(owner: WorkspaceMembership) -> None:
    mixed = create_section(owner, template_key="mixed_portfolio")
    funds = create_section(owner, template_key="funds")
    equities = create_section(owner, template_key="stocks_etfs")
    account = Account.objects.create(
        workspace=owner.workspace,
        name="Synthetic mixed account",
        kind="funds",
        importer_slug="fund_broker",
        section=mixed,
    )
    with pytest.raises(SectionIncompatibleError, match="importer is incompatible"):
        move_account_to_section(owner, account, equities)
    for kind in (Instrument.Kind.FUND, Instrument.Kind.ETF):
        add_trade(account, kind)
    with pytest.raises(SectionIncompatibleError, match="every instrument"):
        move_account_to_section(owner, account, funds)
    destination = create_section(
        owner,
        engine=SectionEngine.TRADED_PORTFOLIO,
        name="Synthetic funds and ETFs",
        config={"allowed_instrument_kinds": ["fund", "etf"]},
    )
    assert move_account_to_section(owner, account, destination).section_id == destination.id
    assert account.transactions.count() == 2
    account.refresh_from_db()
    assert account.importer_slug == "fund_broker"


def add_trade(account: Account, kind: str) -> None:
    Transaction.objects.create(
        account=account,
        instrument=Instrument.objects.create(kind=kind, name=f"Synthetic {kind}"),
        trade_date=date(2026, 1, 1),
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("1"),
        net_amount=Decimal("7"),
    )


@pytest.mark.django_db
@pytest.mark.parametrize("placement", ["owned", "shared", "owned_and_shared"])
def test_transaction_writes_validate_all_account_sections(
    owner: WorkspaceMembership, placement: str
) -> None:
    account = Account.objects.create(
        workspace=owner.workspace, name="Synthetic fund", kind=Account.Kind.FUNDS
    )
    stale_account = Account.objects.get(pk=account.pk)
    if placement == "owned":
        etfs = create_section(owner, template_key="etfs_only")
        move_account_to_section(owner, account, etfs)
    else:
        target = workspace("etf-share-target")
        etfs = WorkspaceSection.objects.create(
            workspace=target,
            slug="etfs",
            name="Synthetic ETFs",
            engine=SectionEngine.TRADED_PORTFOLIO,
            config={"allowed_instrument_kinds": ["etf"]},
        )
        if placement == "owned_and_shared":
            mixed = create_section(owner, template_key="mixed_portfolio")
            move_account_to_section(owner, account, mixed)
            other_target = workspace("mixed-share-target")
            other_section = WorkspaceSection.objects.create(
                workspace=other_target,
                slug="mixed",
                name="Synthetic mixed",
                engine=SectionEngine.TRADED_PORTFOLIO,
                config={"allowed_instrument_kinds": ["fund", "etf"]},
            )
            AssetShare.objects.create(
                target=other_target, target_section=other_section, account=account
            )
        AssetShare.objects.create(target=target, target_section=etfs, account=account)

    if placement == "owned":
        section_for_request = etfs
    elif placement == "owned_and_shared":
        section_for_request = mixed
    else:
        owner_mixed = create_section(owner, template_key="mixed_portfolio")
        move_account_to_section(owner, account, owner_mixed)
        section_for_request = owner_mixed

    instrument = Instrument.objects.create(kind=Instrument.Kind.FUND, name="Synthetic fund")
    InstrumentIdentifier.objects.create(
        instrument=instrument, scheme=InstrumentIdentifier.Scheme.ISIN, value="SYNTH-FUND-001"
    )
    WorkspaceInstrument.objects.create(workspace=owner.workspace, instrument=instrument)
    client = APIClient()
    client.force_authenticate(user=owner.user)
    response = client.post(
        f"/api/sections/{section_for_request.pk}/transactions",
        {
            "account_id": str(account.pk),
            "instrument_id": str(instrument.pk),
            "trade_date": "2026-01-01",
            "operation_type": "buy",
            "quantity": "1",
            "unit_price": "7",
            "net_amount": "7",
        },
        format="json",
        HTTP_ACCEPT_LANGUAGE="en",
    )
    assert response.status_code == 400
    assert response.json()["error"] == "The asset does not belong in this section"
    with pytest.raises(ValidationError) as error:
        Transaction.objects.create(
            account=stale_account,
            instrument=instrument,
            trade_date=date(2026, 1, 1),
            operation_type=Transaction.OperationType.BUY,
            quantity=Decimal("1"),
            net_amount=Decimal("7"),
        )
    assert set(error.value.message_dict) == {"instrument"}
    assert not account.transactions.exists()
    add_trade(account, Instrument.Kind.ETF)
    account.refresh_from_db()
    account.name = "Synthetic renamed fund"
    account.save(update_fields=("name",))
    account.full_clean()


@pytest.mark.django_db
def test_account_edit_cannot_change_the_engine_of_an_incoming_share(
    owner: WorkspaceMembership,
) -> None:
    funds = create_section(owner, template_key="funds")
    account = Account.objects.create(
        workspace=workspace("account-edit-source"), name="Synthetic fund", kind=Account.Kind.FUNDS
    )
    share = AssetShare.objects.create(target=owner.workspace, target_section=funds, account=account)
    account.kind = Account.Kind.SAVINGS
    account.tracking_mode = Account.TrackingMode.BALANCE

    with pytest.raises(
        ValidationError, match="Section engine must match the account tracking mode"
    ):
        account.clean()
    with pytest.raises(
        ValidationError, match="Section engine must match the account tracking mode"
    ):
        account.save(update_fields=("kind",))

    account.refresh_from_db()
    assert account.kind == Account.Kind.FUNDS
    assert account.tracking_mode == Account.TrackingMode.TRADED
    account.full_clean()
    share.full_clean()


@pytest.mark.django_db
def test_account_admin_reports_section_compatibility_errors(
    owner: WorkspaceMembership,
) -> None:
    funds = create_section(owner, template_key="funds")
    account = Account.objects.create(
        workspace=owner.workspace, name="Synthetic fund", kind=Account.Kind.FUNDS, section=funds
    )
    request = RequestFactory().get("/admin/")
    request.user = User.objects.create_superuser(
        email="section-importer-admin@example.com", password="synthetic-testing-password"
    )
    form_class = admin.site.get_model_admin(Account).get_form(request, account, change=True)
    data = model_to_dict(account, fields=form_class.base_fields)
    assert "section" not in form_class.base_fields

    importer_form = form_class(data={**data, "importer_slug": "trade_republic"}, instance=account)
    assert not importer_form.is_valid()
    assert importer_form.errors["importer_slug"] == [
        "The account importer is incompatible with the section"
    ]

    account.refresh_from_db()
    other = workspace("account-admin-other")
    workspace_form = form_class(data={**data, "workspace": other.pk}, instance=account)
    assert not workspace_form.is_valid()
    assert workspace_form.non_field_errors() == ["Section must belong to the account workspace"]


@pytest.mark.django_db
def test_account_clean_and_partial_save_validate_traded_placement(
    owner: WorkspaceMembership,
) -> None:
    funds = create_section(owner, template_key="funds")
    stocks = create_section(owner, template_key="stocks_etfs")
    account = Account.objects.create(
        workspace=owner.workspace, name="Synthetic fund", kind="funds", section=funds
    )
    account.section = stocks
    account.importer_slug = "trade_republic"
    with pytest.raises(ValidationError, match="importer is incompatible"):
        account.save(update_fields=("importer_slug",))

    account.refresh_from_db()
    add_trade(account, Instrument.Kind.FUND)
    account.section = stocks
    with pytest.raises(ValidationError, match="every instrument"):
        account.clean()
    with pytest.raises(ValidationError, match="every instrument"):
        account.save(update_fields=("section_id",))

    account.section = funds
    account.tracking_mode = Account.TrackingMode.BALANCE
    with pytest.raises(ValidationError, match="tracking mode"):
        account.save(update_fields=("tracking_mode",))

    account.section = stocks
    account.save(update_fields=("name",))
    account.refresh_from_db()
    assert account.section_id == funds.id
    assert account.importer_slug == "" and account.tracking_mode == Account.TrackingMode.TRADED


@pytest.mark.django_db
def test_share_checks_importer_and_history_in_the_target_section(
    owner: WorkspaceMembership,
) -> None:
    funds = create_section(owner, template_key="funds")
    mixed = create_section(owner, template_key="mixed_portfolio")
    account = Account.objects.create(
        workspace=workspace("traded-source"),
        kind="funds",
        name="Synthetic traded share",
        importer_slug="trade_republic",
    )
    share = AssetShare.objects.create(target=owner.workspace, target_section=mixed, account=account)
    share.target_section = funds
    with pytest.raises(ValidationError, match="importer is incompatible"):
        share.clean()
    with pytest.raises(ValidationError, match="importer is incompatible"):
        share.save(update_fields=("target_section",))

    account.importer_slug = ""
    account.save(update_fields=("importer_slug",))
    add_trade(account, Instrument.Kind.ETF)
    with pytest.raises(ValidationError, match="every instrument"):
        share.save()
    share.refresh_from_db()
    assert share.target_section == mixed

    share.target_section = funds
    account.transactions.all().delete()
    share.save(update_fields=("target_section",))
    account.importer_slug = "trade_republic"
    with pytest.raises(ValidationError, match="importer is incompatible"):
        account.save(update_fields=("importer_slug",))


@pytest.mark.django_db
@pytest.mark.parametrize("incoming", [False, True])
def test_narrowing_section_config_validates_owned_and_incoming_accounts(
    owner: WorkspaceMembership, incoming: bool
) -> None:
    mixed = create_section(owner, template_key="mixed_portfolio")
    account = Account.objects.create(
        workspace=workspace("narrow-source") if incoming else owner.workspace,
        name="Synthetic mixed account",
        kind="funds",
        importer_slug="fund_broker",
        section=None if incoming else mixed,
    )
    if incoming:
        AssetShare.objects.create(target=owner.workspace, target_section=mixed, account=account)
    add_trade(account, Instrument.Kind.ETF)

    with pytest.raises(SectionIncompatibleError, match="every instrument"):
        update_section(owner, mixed, config={"allowed_instrument_kinds": ["fund"]})
    with pytest.raises(SectionIncompatibleError, match="importer is incompatible"):
        update_section(owner, mixed, config={"allowed_instrument_kinds": ["etf"]})
    mixed.refresh_from_db()
    assert set(mixed.config["allowed_instrument_kinds"]) == {"fund", "etf", "stock", "crypto"}
    assert update_section(
        owner, mixed, config={"allowed_instrument_kinds": ["fund", "etf"]}
    ).config["allowed_instrument_kinds"] == ["fund", "etf"]


@pytest.mark.django_db
def test_overview_and_portfolio_preferences(owner: WorkspaceMembership) -> None:
    current, user = owner.workspace, owner.user
    both = create_section(owner, template_key="savings", include_in_portfolio=True)
    overview_only = create_section(owner, template_key="checking_liquidity")
    portfolio_only = create_section(owner, template_key="stocks_only")
    overview = effective_overview_sections(user, current)
    portfolio = effective_portfolio_sections(user, current)
    assert overview.included_section_ids == (both.id, overview_only.id)
    assert portfolio.included_section_ids == (both.id, portfolio_only.id)
    assert overview.source == portfolio.source == "workspace_default"
    assert not overview.include_manual_assets and portfolio.include_manual_assets

    other = workspace("preference-other")
    outside = WorkspaceSection.objects.create(
        workspace=other,
        name="Synthetic outside",
        slug="outside",
        engine="balance_accounts",
    )
    save_overview_section_preference(user, current, [outside.id, portfolio_only.id], False)
    save_portfolio_section_preference(user, current, [], False)
    overview = effective_overview_sections(user, current)
    portfolio = effective_portfolio_sections(user, current)
    assert overview.included_section_ids == (portfolio_only.id,)
    assert portfolio.included_section_ids == ()
    assert overview.source == portfolio.source == "personal"
    assert not overview.include_manual_assets and not portfolio.include_manual_assets

    # Filter unsafe or stale IDs in stored selections, including earlier direct edits.
    legacy = SummaryPreference.objects.get(user=user, workspace=current)
    legacy.included_sources = ["stocks"]
    legacy.included_section_ids.append(str(outside.id))
    legacy.save()
    newer = create_section(owner, template_key="deposits", include_in_portfolio=True)
    include_new_section_in_creator_preferences(user, newer)
    assert effective_overview_sections(user, current).included_section_ids == (
        portfolio_only.id,
        newer.id,
    )
    assert effective_portfolio_sections(user, current).included_section_ids == (newer.id,)
    archive_section(owner, newer)
    assert effective_overview_sections(user, current).included_section_ids == (portfolio_only.id,)
    assert effective_portfolio_sections(user, current).included_section_ids == ()

    save_overview_section_preference(user, current, None)
    save_portfolio_section_preference(user, current, None)
    assert effective_overview_sections(user, current) == overview.__class__(
        (both.id, overview_only.id), False, "workspace_default"
    )
    assert effective_portfolio_sections(user, current) == portfolio.__class__(
        (both.id, portfolio_only.id), True, "workspace_default"
    )
    assert not SummaryPreference.objects.filter(pk=legacy.pk).exists()


@pytest.mark.django_db
def test_legacy_and_section_overview_preferences_stay_in_sync(owner: WorkspaceMembership) -> None:
    current, user = owner.workspace, owner.user
    balance(current)
    SummaryPreference.objects.create(user=user, workspace=current, included_sources=["savings"])
    backfill_workspace_sections(current)
    liquid = current.sections.get(template_key="savings")
    stocks = create_section(owner, template_key="stocks_etfs")
    assert effective_overview_sections(user, current).included_section_ids == (liquid.id,)

    update_preferences(user=user, language=None, workspace=current, summary_sources=[])
    empty = effective_overview_sections(user, current)
    assert empty.source == "personal"
    assert empty.included_section_ids == () and not empty.include_manual_assets
    assert SummaryPreference.objects.get(user=user, workspace=current).included_sources == []

    update_preferences(
        user=user, language=None, workspace=current, summary_sources=["stocks", "manual_assets"]
    )
    selected = effective_overview_sections(user, current)
    assert selected.included_section_ids == (stocks.id,) and selected.include_manual_assets
    assert SummaryPreference.objects.get(user=user, workspace=current).included_sources == [
        "stocks",
        "manual_assets",
    ]

    save_overview_section_preference(user, current, None)
    backfill_workspace_sections(current)
    assert not SummaryPreference.objects.filter(user=user, workspace=current).exists()
    assert effective_overview_sections(user, current).source == "workspace_default"
    assert effective_overview_sections(user, current).included_section_ids == (liquid.id,)
    assert not effective_overview_sections(user, current).include_manual_assets


@pytest.mark.django_db
@pytest.mark.parametrize("sources", [["savings"], []])
def test_legacy_overview_saved_before_backfill_keeps_its_selection(
    owner: WorkspaceMembership, sources: list[str]
) -> None:
    current, user = owner.workspace, owner.user
    balance(current)
    update_preferences(user=user, language=None, workspace=current, summary_sources=sources)

    preference = SummaryPreference.objects.get(user=user, workspace=current)
    assert preference.included_sources == sources
    assert not preference.uses_section_ids
    assert preference.included_section_ids == []

    backfill_workspace_sections(current)
    savings = current.sections.get(template_key="savings")
    preference.refresh_from_db()
    overview = effective_overview_sections(user, current)
    assert preference.uses_section_ids and overview.source == "personal"
    assert overview.included_section_ids == ((savings.pk,) if sources else ())


@pytest.mark.django_db
@pytest.mark.parametrize("sources", [[], ["manual_assets"]])
def test_inherited_overview_respects_installation_manual_assets(
    owner: WorkspaceMembership, sources: list[str]
) -> None:
    settings = InstallationSettings.load()
    settings.default_summary_sources = sources
    settings.save()
    balance(owner.workspace)
    backfill_workspace_sections(owner.workspace)
    assert owner.workspace.sections.exists()
    overview = effective_overview_sections(owner.user, owner.workspace)
    assert overview.source == "workspace_default"
    assert overview.included_section_ids == ()
    assert overview.include_manual_assets == ("manual_assets" in sources)
    assert effective_portfolio_sections(owner.user, owner.workspace).include_manual_assets


@pytest.mark.django_db
@pytest.mark.parametrize("invalid", [42, {}, "invalid", [42], ["invalid"], [["invalid"]]])
def test_malformed_section_preferences_are_rejected_and_inherit_safely(
    owner: WorkspaceMembership, invalid: object
) -> None:
    current, user = owner.workspace, owner.user
    both = create_section(owner, template_key="savings", include_in_portfolio=True)
    save_overview_section_preference(user, current, [], True)
    save_portfolio_section_preference(user, current, [], False)
    overview = SummaryPreference.objects.get(user=user, workspace=current)
    portfolio = PortfolioPreference.objects.get(user=user, workspace=current)
    for preference in (overview, portfolio):
        preference.included_section_ids = invalid
        with pytest.raises(ValidationError, match="list of UUID strings"):
            preference.clean()
        with pytest.raises(ValidationError, match="list of UUID strings"):
            preference.save(update_fields=("included_section_ids",))
    SummaryPreference.objects.filter(pk=overview.pk).update(included_section_ids=invalid)
    PortfolioPreference.objects.filter(pk=portfolio.pk).update(included_section_ids=invalid)

    new = create_section(owner, template_key="savings", include_in_portfolio=True)
    effective_overview = effective_overview_sections(user, current)
    effective_portfolio = effective_portfolio_sections(user, current)
    assert effective_overview.source == effective_portfolio.source == "workspace_default"
    assert (
        effective_overview.included_section_ids
        == effective_portfolio.included_section_ids
        == (both.id, new.id)
    )
    assert (
        not effective_overview.include_manual_assets and effective_portfolio.include_manual_assets
    )


@pytest.mark.django_db
def test_starter_kits_are_localized_and_repeatable(owner: WorkspaceMembership) -> None:
    assert apply_starter_kit(owner, "empty") == []
    with pytest.raises(UnknownTemplateError):
        apply_starter_kit(owner, "absent")
    with pytest.raises(UnknownTemplateError):
        create_section(owner, template_key="absent")
    installation = InstallationSettings.load()
    installation.default_starter_kit = "simple_saver"
    installation.save()
    sections = apply_starter_kit(owner, language="en")
    assert [section.name for section in sections] == ["Savings", "Checking and cash"]
    assert apply_starter_kit(owner) == []
    assert owner.workspace.sections.count() == 2
    assert all(section.patrimony_bucket == "liquid" for section in sections)


@pytest.mark.django_db
def test_runtime_backfill_handles_shared_only_and_empty_workspaces(
    owner: WorkspaceMembership,
) -> None:
    source, target, empty = owner.workspace, workspace("shared-only"), workspace("empty")
    account = Account.objects.create(workspace=source, name="Synthetic stocks", kind="stocks")
    Account.objects.filter(pk=account.pk).update(tracking_mode=Account.TrackingMode.BALANCE)
    investment = project(source)
    account_share = AssetShare.objects.create(target=target, account=account)
    project_share = AssetShare.objects.create(target=target, real_estate=investment)
    preference = SummaryPreference.objects.create(
        user=owner.user, workspace=target, included_sources=["manual_assets", "stocks", "savings"]
    )
    # A user-created section can already occupy the canonical slug.
    WorkspaceSection.objects.create(
        workspace=source,
        name="Synthetic custom",
        slug="stocks",
        engine="balance_accounts",
    )
    backfill_workspace_sections(target, language="en")
    account.refresh_from_db()
    assert account.tracking_mode == Account.TrackingMode.TRADED
    for _ in range(2):
        for current in (source, target, empty):
            backfill_workspace_sections(current, language="en")
    assert set(source.sections.values_list("slug", flat=True)) == {
        "stocks",
        "stocks-2",
        "crowdfunding",
    }
    assert set(target.sections.values_list("slug", flat=True)) == {"stocks", "crowdfunding"}
    assert not empty.sections.exists()
    account.refresh_from_db()
    investment.refresh_from_db()
    account_share.refresh_from_db()
    project_share.refresh_from_db()
    preference.refresh_from_db()
    assert account.tracking_mode == Account.TrackingMode.TRADED
    assert account.section == source.sections.get(slug="stocks-2")
    assert investment.section == source.sections.get(slug="crowdfunding")
    assert account_share.target_section == target.sections.get(slug="stocks")
    assert project_share.target_section == target.sections.get(slug="crowdfunding")
    assert preference.uses_section_ids and preference.include_manual_assets
    assert preference.included_section_ids == [str(account_share.target_section_id)]


@pytest.mark.django_db
@pytest.mark.parametrize("has_active_compatible", [False, True])
def test_runtime_backfill_uses_only_active_compatible_sections(
    owner: WorkspaceMembership, has_active_compatible: bool
) -> None:
    current = owner.workspace
    archived = create_section(owner, template_key="funds", slug="funds")
    archive_section(owner, archived)
    incompatible = create_section(
        owner, template_key="funds", slug="funds-2", config={"allowed_instrument_kinds": ["stock"]}
    )
    account = Account.objects.create(workspace=current, name="Synthetic unplaced", kind="funds")
    share = AssetShare.objects.create(
        target=current,
        account=Account.objects.create(
            workspace=workspace("backfill-source"), name="Synthetic shared funds", kind="funds"
        ),
    )
    eligible = []
    if has_active_compatible:
        eligible = [create_section(owner, template_key="funds") for _ in range(2)]
        current.sections.filter(pk__in=[section.pk for section in eligible]).update(
            created_at=incompatible.created_at, sort_order=incompatible.sort_order
        )
    backfill_workspace_sections(current)
    account.refresh_from_db()
    share.refresh_from_db()

    section = account.section
    assert section is not None and section.archived_at is None
    assert section not in (archived, incompatible)
    assert share.target_section_id == section.id
    assert section.config["allowed_instrument_kinds"] == ["fund"]
    if eligible:
        assert section.id == min(candidate.id for candidate in eligible)
        assert current.sections.count() == 4
    else:
        assert section.slug == "funds-3"
        assert current.sections.count() == 3


@pytest.mark.django_db
def test_runtime_backfill_covers_owned_and_shared_holdings_and_importers(
    owner: WorkspaceMembership,
) -> None:
    current = owner.workspace
    narrow = create_section(owner, template_key="funds")
    account = Account.objects.create(workspace=current, name="Synthetic funds", kind="funds")
    add_trade(account, Instrument.Kind.ETF)
    incoming = Account.objects.create(
        workspace=workspace("mixed-backfill-source"),
        name="Synthetic incoming funds",
        kind="funds",
        importer_slug="kraken_spot",
    )
    add_trade(incoming, Instrument.Kind.STOCK)
    share = AssetShare.objects.create(target=current, account=incoming)
    update_preferences(user=owner.user, language=None, workspace=current, summary_sources=["funds"])
    assert not SummaryPreference.objects.get(user=owner.user, workspace=current).uses_section_ids
    backfill_workspace_sections(current)

    account.refresh_from_db()
    share.refresh_from_db()
    assert account.section is not None and account.section != narrow
    assert set(account.section.config["allowed_instrument_kinds"]) == {
        "fund",
        "etf",
        "stock",
        "crypto",
    }
    assert share.target_section_id == account.section_id
    account.full_clean()
    share.full_clean()
    assert effective_overview_sections(owner.user, current).included_section_ids == (
        account.section_id,
    )
    update_preferences(user=owner.user, language=None, workspace=current, summary_sources=["funds"])
    assert effective_overview_sections(owner.user, current).included_section_ids == (
        account.section_id,
    )


@pytest.mark.django_db(transaction=True)
def test_migration_backfills_historical_rows_idempotently() -> None:
    before = [
        ("workspaces", "0005_workspace_is_personal_assetshare"),
        ("common", "0004_summary_preferences"),
        ("accounts", "0008_snapshot_currency"),
        ("real_estate", "0008_remove_realestateinvestment_legacy_id"),
        ("transactions", "0004_transaction_quote_currency_length"),
        ("market_data", "0010_seed_byd_stock_split"),
    ]
    after = ("workspaces", "0007_backfill_workspace_sections")
    executor = MigrationExecutor(connection)
    executor.migrate(before)
    try:
        apps = executor.loader.project_state(before).apps
        OldWorkspace = apps.get_model("workspaces", "Workspace")
        OldAccount = apps.get_model("accounts", "Account")
        OldProject = apps.get_model("real_estate", "RealEstateInvestment")
        OldShare = apps.get_model("workspaces", "AssetShare")
        OldManualAsset = apps.get_model("portfolio", "ManualAsset")
        OldUser = apps.get_model("users", "User")
        OldSummary = apps.get_model("common", "SummaryPreference")
        OldSettings = apps.get_model("common", "InstallationSettings")
        OldInstrument = apps.get_model("market_data", "Instrument")
        OldTransaction = apps.get_model("transactions", "Transaction")
        owned_id, target_id, empty_id = [
            OldWorkspace.objects.create(name=f"Synthetic {slug}", slug=slug).pk
            for slug in ("migration-owned", "migration-target", "migration-empty")
        ]
        rows = {
            kind: OldAccount.objects.create(
                workspace_id=owned_id, name=f"Synthetic {kind}", kind=kind
            )
            for kind in ("savings", "manual_investment", "funds", "stocks", "crypto")
        }
        rows["funds"].importer_slug = "trade_republic"
        rows["funds"].save(update_fields=("importer_slug",))
        etf = OldInstrument.objects.create(kind="etf", name="Synthetic historical ETF")
        OldTransaction.objects.create(
            account_id=rows["funds"].pk,
            instrument_id=etf.pk,
            trade_date=date(2026, 1, 1),
            operation_type="buy",
            quantity=Decimal("1"),
            net_amount=Decimal("7"),
        )
        investment_id = OldProject.objects.create(
            workspace_id=owned_id,
            name="Synthetic historical property",
            start_date=date(2026, 1, 1),
            currency="EUR",
        ).pk
        shares = {
            "funds": OldShare.objects.create(target_id=target_id, account_id=rows["funds"].pk).pk,
            "crowdfunding": OldShare.objects.create(
                target_id=target_id, real_estate_id=investment_id
            ).pk,
        }
        manual_id = OldManualAsset.objects.create(
            workspace_id=owned_id,
            name="Synthetic historical asset",
            value=Decimal("5"),
            currency="EUR",
            valued_at=date(2026, 1, 1),
        ).pk
        manual_share_id = OldShare.objects.create(target_id=empty_id, manual_asset_id=manual_id).pk
        user_id = OldUser.objects.create(email="historical-section@example.com").pk
        preference_id = OldSummary.objects.create(
            user_id=user_id,
            workspace_id=target_id,
            included_sources=["manual_assets", "funds", "crypto"],
        ).pk
        empty_preference_id = OldSummary.objects.create(
            user_id=user_id, workspace_id=empty_id, included_sources=[]
        ).pk
        OldSettings.objects.update_or_create(
            pk=1, defaults={"default_language": "en", "default_summary_sources": ["funds"]}
        )

        executor = MigrationExecutor(connection)
        schema = executor.loader.graph.node_map[after].parents
        phase_one_schema = [node.key for node in schema]
        executor.migrate(phase_one_schema)
        Section = executor.loader.project_state(phase_one_schema).apps.get_model(
            "workspaces", "WorkspaceSection"
        )
        Section.objects.create(
            workspace_id=owned_id,
            template_key="savings",
            engine="balance_accounts",
            name="Synthetic archived savings",
            slug="savings",
            archived_at=timezone.now(),
        )
        Section.objects.create(
            workspace_id=target_id,
            template_key="funds",
            engine="traded_portfolio",
            name="Synthetic archived funds",
            slug="funds-archived",
            archived_at=timezone.now(),
            config={"allowed_instrument_kinds": ["fund"]},
        )
        Section.objects.create(
            workspace_id=target_id,
            template_key="funds",
            engine="traded_portfolio",
            name="Synthetic incompatible funds",
            slug="funds-incompatible",
            config={"allowed_instrument_kinds": ["stock"]},
        )
        Section.objects.create(
            workspace_id=target_id,
            template_key="funds",
            engine="traded_portfolio",
            name="Funds",
            slug="funds",
            config={"allowed_instrument_kinds": ["fund"]},
            include_in_net_worth=True,
        )

        executor = MigrationExecutor(connection)
        executor.migrate([after])
        migrated_apps = executor.loader.project_state([after]).apps
        migration = import_module("apps.workspaces.migrations.0007_backfill_workspace_sections")
        listed_ids = set(WorkspaceSection.objects.values_list("id", flat=True))
        with connection.schema_editor() as editor:
            migration.backfill_sections(migrated_apps, editor)
        assert set(WorkspaceSection.objects.values_list("id", flat=True)) == listed_ids
        assert WorkspaceSection.objects.filter(workspace_id=owned_id).count() == 7
        assert not WorkspaceSection.objects.filter(workspace_id=empty_id).exists()
        targets = {
            section.slug: section
            for section in WorkspaceSection.objects.filter(workspace_id=target_id)
        }
        assert set(targets) == {
            "funds",
            "funds-2",
            "funds-archived",
            "funds-incompatible",
            "crowdfunding",
        }
        assert targets["funds"].name == "Funds"
        assert targets["funds"].include_in_net_worth
        assert targets["funds-2"].include_in_net_worth
        assert set(targets["funds-2"].config["allowed_instrument_kinds"]) == {
            "fund",
            "etf",
            "stock",
        }
        assert not targets["crowdfunding"].include_in_net_worth
        for kind, row in rows.items():
            account = Account.objects.get(pk=row.pk)
            assert account.tracking_mode == (
                "balance" if kind in {"savings", "manual_investment"} else "traded"
            )
            assert account.section and account.section.workspace_id == owned_id
            assert account.section.archived_at is None
            if kind == "savings":
                assert account.section.slug == "savings-2"
            if kind == "funds":
                assert set(account.section.config["allowed_instrument_kinds"]) == {
                    "fund",
                    "etf",
                    "stock",
                }
            account.full_clean()
        for slug, share_id in shares.items():
            share = AssetShare.objects.get(pk=share_id)
            assert share.target_section_id == targets["funds-2" if slug == "funds" else slug].id
            share.full_clean()
        assert AssetShare.objects.get(pk=manual_share_id).target_section_id is None
        assert RealEstateInvestment.objects.get(pk=investment_id).section_id is not None
        preference = SummaryPreference.objects.get(pk=preference_id)
        assert preference.included_sources == ["manual_assets", "funds", "crypto"]
        assert preference.included_section_ids == [str(targets["funds-2"].id)]
        assert preference.uses_section_ids and preference.include_manual_assets
        empty = SummaryPreference.objects.get(pk=empty_preference_id)
        assert empty.uses_section_ids and not empty.include_manual_assets
        assert empty.included_section_ids == []
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
