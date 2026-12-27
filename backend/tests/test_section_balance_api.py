"""Contracts for the section-scoped balance account engine."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
import yaml
from apps.accounts.models import Account, AccountSnapshot
from apps.market_data import fx
from apps.market_data.models import WorkspaceFxOverride
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership, WorkspaceSection
from django.db import connection
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

SECTION_ACCOUNTS = "/api/sections/{section_id}/accounts"
SECTION_HISTORY = "/api/sections/{section_id}/history"
MONTH_CLOSE = "2026-02-28"


@pytest.fixture
def section(api_session: tuple[APIClient, User]) -> WorkspaceSection:
    _, user = api_session
    return make_section(user.memberships.get().workspace)


def make_section(workspace: Workspace, slug: str = "reserve", **fields: Any) -> WorkspaceSection:
    return WorkspaceSection.objects.create(
        workspace=workspace,
        slug=slug,
        name="Synthetic reserves",
        **{"engine": "balance_accounts", "patrimony_bucket": "liquid", **fields},
    )


def accounts_url(section: WorkspaceSection) -> str:
    return SECTION_ACCOUNTS.format(section_id=section.pk)


def history_url(section: WorkspaceSection) -> str:
    return SECTION_HISTORY.format(section_id=section.pk)


def create_account(client: APIClient, section: WorkspaceSection, **fields: Any) -> Any:
    response = client.post(
        accounts_url(section), {"name": "Synthetic account", **fields}, format="json"
    )
    assert response.status_code == 201, response.data
    return response.json()


def snapshot_payload(account_id: str, **fields: Any) -> dict[str, Any]:
    return {"account_id": account_id, "date": "2026-02-05", "value": "200.00", **fields}


def test_owned_account_crud(api_session: tuple[APIClient, User], section: WorkspaceSection) -> None:
    client, _ = api_session
    section.config = {"default_subtype": "Synthetic subtype"}
    section.save(update_fields=("config",))
    other = make_section(section.workspace, "synthetic-pension", patrimony_bucket="invested")
    account = create_account(client, section, platform="Synthetic bank", currency="eur")
    invested = create_account(client, other)
    assert account == {
        "id": account["id"],
        "section_id": str(section.pk),
        "name": "Synthetic account",
        "platform": "Synthetic bank",
        "subtype": "Synthetic subtype",
        "currency": "EUR",
        "tracking_mode": "balance",
        "workspace_id": str(section.workspace_id),
        "workspace_name": "",
        "is_shared": False,
        "can_edit": True,
        "can_delete": True,
        "allow_contributions": True,
    }
    assert Account.objects.get(pk=account["id"]).kind == Account.Kind.SAVINGS
    assert Account.objects.get(pk=invested["id"]).kind == Account.Kind.MANUAL_INVESTMENT
    assert client.get(accounts_url(section)).json() == [account]
    assert client.get(accounts_url(other)).json() == [invested]

    detail = f"{accounts_url(section)}/{account['id']}"
    response = client.patch(detail, {"platform": "", "name": "Updated synthetic"}, format="json")
    assert response.status_code == 200
    assert response.json() == {**account, "name": "Updated synthetic", "platform": ""}
    for immutable in ("section", "section_id", "tracking_mode", "kind"):
        assert client.patch(detail, {immutable: "invalid"}, format="json").status_code == 400
    assert client.patch(detail, {"currency": "!!!"}, format="json").status_code == 400
    assert client.patch(f"{accounts_url(other)}/{account['id']}", {}).status_code == 404

    history = history_url(section)
    assert client.post(history, snapshot_payload(account["id"]), format="json").status_code == 201
    assert client.delete(detail).json() == {"ok": True}
    assert client.get(accounts_url(section)).json() == []
    assert client.get(history).json() == []
    assert not AccountSnapshot.objects.filter(account_id=account["id"]).exists()


def test_snapshot_crud_with_fx_and_atomic_month_changes(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account = create_account(client, section, currency="USD")["id"]
    WorkspaceFxOverride.objects.create(
        workspace=section.workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=date(2026, 2, 27),
        rate=Decimal("0.8"),
    )
    for day in (date(2026, 3, 31), date(2026, 4, 30)):
        WorkspaceFxOverride.objects.create(
            workspace=section.workspace,
            quote_currency="USD",
            base_currency="EUR",
            rate_date=day,
            rate=Decimal("0.8"),
        )
    history = history_url(section)
    response = client.post(
        history, snapshot_payload(account, contribution="40", earnings="5"), format="json"
    )
    assert response.status_code == 201, response.data
    row = response.json()
    assert row == {
        "id": row["id"],
        "account_id": account,
        "date": MONTH_CLOSE,
        "value": "200.00000000",
        "contribution": "40.00000000",
        "earnings": "5.00000000",
        "currency": "USD",
        "base_currency": "EUR",
        "base_value": 160,
        "base_contribution": 32,
        "base_earnings": 4,
        "fx_rate_to_base": 0.8,
        "fx_rate_date": "2026-02-27",
        "fx_source": "manual",
    }

    feb_url = f"{history}/{account}/{MONTH_CLOSE}"
    response = client.patch(feb_url, {"value": "175", "earnings": "2"}, format="json")
    assert response.status_code == 200, response.data
    assert response.json()["base_value"] == 140
    assert response.json()["contribution"] == "40.00000000"

    march = client.post(
        history, snapshot_payload(account, date="2026-03-01", value="185"), format="json"
    )
    assert march.status_code == 201
    assert march.json()["earnings"] == "10.00000000"
    assert client.patch(feb_url, {"date": "2026-03-12"}, format="json").status_code == 409
    assert client.get(history).json()[0]["date"] == MONTH_CLOSE
    march_url = f"{history}/{account}/2026-03-31"
    moved = client.patch(march_url, {"date": "2026-04-04"}, format="json")
    assert moved.status_code == 200, moved.data
    assert moved.json()["id"] == march.json()["id"]
    assert moved.json()["date"] == "2026-04-30"
    assert client.patch(march_url, {}, format="json").status_code == 404
    assert client.delete(f"{history}/{account}/bad-date").status_code == 400

    WorkspaceFxOverride.objects.create(
        workspace=section.workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=date(2026, 5, 29),
        rate=Decimal("2"),
    )
    failed = client.patch(
        f"{history}/{account}/2026-04-30",
        {"date": "2026-05-01", "value": "9999999999999999.00000000", "earnings": 0},
        format="json",
    )
    assert failed.status_code == 400
    assert AccountSnapshot.objects.get(pk=moved.json()["id"]).date == date(2026, 4, 30)

    assert client.delete(feb_url).json() == {"ok": True}
    assert client.get(history).json() == [moved.json()]


def test_section_disables_snapshot_contributions(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    section.config = {"allow_contributions": False}
    section.save(update_fields=("config",))
    account_id = create_account(client, section)["id"]
    path = history_url(section)
    assert (
        client.post(
            path, snapshot_payload(account_id, contribution="35"), format="json"
        ).status_code
        == 400
    )
    response = client.post(path, snapshot_payload(account_id), format="json")
    assert response.status_code == 201
    assert response.json()["contribution"] == "0.00000000"
    assert response.json()["base_contribution"] == 0
    response = client.patch(
        f"{path}/{account_id}/{MONTH_CLOSE}", {"contribution": "25"}, format="json"
    )
    assert response.status_code == 400
    assert client.get(path).json()[0]["contribution"] == "0.00000000"


def test_snapshot_patch_preserves_omitted_amounts_and_recalculates_on_null(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account_id = create_account(client, section)["id"]
    path = history_url(section)
    assert (
        client.post(
            path, snapshot_payload(account_id, date="2026-01-05", value="150"), format="json"
        ).status_code
        == 201
    )
    response = client.post(
        path, snapshot_payload(account_id, contribution="40", earnings="5"), format="json"
    )
    assert response.status_code == 201
    original = response.json()
    before = AccountSnapshot.objects.get(pk=original["id"]).updated_at
    detail = f"{path}/{account_id}/{MONTH_CLOSE}"
    assert client.patch(detail, {}, format="json").json() == original
    assert AccountSnapshot.objects.get(pk=original["id"]).updated_at == before

    section.config = {"allow_contributions": False}
    section.save(update_fields=("config",))
    changed = client.patch(detail, {"value": "210"}, format="json").json()
    assert changed["value"] == "210.00000000"
    assert changed["contribution"] == "40.00000000"
    assert changed["earnings"] == "5.00000000"
    calculated = client.patch(detail, {"earnings": None}, format="json").json()
    assert calculated["contribution"] == "40.00000000"
    assert calculated["earnings"] == "20.00000000"


def test_snapshot_edit_preserves_denomination_and_same_date_fx(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account_id = create_account(client, section, currency="USD")["id"]
    path = history_url(section)
    pair = {"workspace": section.workspace, "quote_currency": "USD", "base_currency": "EUR"}
    february = WorkspaceFxOverride.objects.create(
        **pair, rate_date=date(2026, 2, 27), rate=Decimal("0.8"), source="synthetic"
    )
    response = client.post(path, snapshot_payload(account_id), format="json")
    assert response.status_code == 201
    february.rate = Decimal("0.9")
    february.save(update_fields=("rate",))
    assert (
        client.patch(
            f"{accounts_url(section)}/{account_id}", {"currency": "EUR"}, format="json"
        ).status_code
        == 200
    )
    detail = f"{path}/{account_id}/{MONTH_CLOSE}"
    amended = client.patch(detail, {"earnings": "5"}, format="json")
    assert amended.status_code == 200, amended.data
    assert amended.json() == {**response.json(), "earnings": "5.00000000", "base_earnings": 4}

    march = client.post(
        path, snapshot_payload(account_id, date="2026-03-03", value="180"), format="json"
    )
    assert march.status_code == 201
    assert march.json()["earnings"] == "20.00000000"

    WorkspaceFxOverride.objects.create(
        **pair, rate_date=date(2026, 4, 30), rate=Decimal("0.95"), source="synthetic move"
    )
    moved = client.patch(detail, {"date": "2026-04-04"}, format="json")
    assert moved.status_code == 200, moved.data
    assert moved.json() == {
        **amended.json(),
        "date": "2026-04-30",
        "base_value": 190,
        "base_earnings": 4.75,
        "fx_rate_to_base": 0.95,
        "fx_rate_date": "2026-04-30",
        "fx_source": "synthetic move",
    }


def test_automatic_earnings_skip_incomparable_balances(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account_id = create_account(client, section)["id"]
    AccountSnapshot.objects.create(
        account_id=account_id, date=date(2025, 12, 31), currency="EUR", value=100
    )
    AccountSnapshot.objects.create(
        account_id=account_id, date=date(2026, 1, 31), currency="USD", value=1000
    )
    closed = client.post(
        history_url(section), snapshot_payload(account_id, value="150"), format="json"
    )
    assert closed.status_code == 201
    assert closed.json()["earnings"] == "50.00000000"


@pytest.mark.parametrize(
    ("language", "message"),
    [
        ("en", "A balance is already recorded for that month. Edit the existing close."),
        ("es-ES", "Ya hay un saldo registrado para ese mes. Edita el cierre existente."),
    ],
)
def test_duplicate_month_close_is_rejected_without_writing(
    language: str, message: str, api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account_id = create_account(client, section)["id"]
    path = history_url(section)
    original = client.post(
        path, snapshot_payload(account_id, contribution="40", earnings="5"), format="json"
    )
    assert original.status_code == 201
    duplicate = client.post(
        path,
        snapshot_payload(account_id, date="2026-02-20", value="999"),
        format="json",
        HTTP_ACCEPT_LANGUAGE=language,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == message
    assert client.get(path).json() == [original.json()]


@pytest.mark.parametrize("field", ["value", "contribution", "earnings"])
def test_rejects_overflow_of_each_converted_amount(
    field: str, api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account_id = create_account(client, section, currency="USD")["id"]
    WorkspaceFxOverride.objects.create(
        workspace=section.workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=date(2026, 2, 28),
        rate=2,
    )
    response = client.post(
        history_url(section),
        snapshot_payload(account_id, **{field: "5000000000000000.00000000"}),
        format="json",
    )
    assert response.status_code == 400, response.data
    assert not AccountSnapshot.objects.filter(account_id=account_id).exists()


def test_rejects_overflow_of_automatically_calculated_native_earnings(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account_id = create_account(client, section)["id"]
    AccountSnapshot.objects.create(
        account_id=account_id, date=date(2026, 1, 31), value=Decimal("-6000000000000000")
    )
    response = client.post(
        history_url(section), snapshot_payload(account_id, value="6000000000000000"), format="json"
    )
    assert response.status_code == 400, response.data
    assert AccountSnapshot.objects.filter(account_id=account_id).count() == 1


@pytest.mark.parametrize("role", ["owner", "editor", "viewer"])
def test_workspace_roles(
    role: str, api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    owner, _ = api_session
    account_id = create_account(owner, section)["id"]
    history = history_url(section)
    assert owner.post(history, snapshot_payload(account_id), format="json").status_code == 201

    member = User.objects.create_user(email=f"{role}-balance@example.test")
    WorkspaceMembership.objects.create(user=member, workspace=section.workspace, role=role)
    client = APIClient()
    client.force_authenticate(member)
    writable = role != "viewer"
    row = client.get(accounts_url(section)).json()[0]
    assert row["can_edit"] is row["can_delete"] is writable
    assert len(client.get(history).json()) == 1
    assert client.post(accounts_url(section), {"name": "Synthetic"}, format="json").status_code == (
        201 if writable else 403
    )
    detail = f"{accounts_url(section)}/{account_id}"
    assert client.patch(detail, {"name": "Updated"}, format="json").status_code == (
        200 if writable else 403
    )
    assert client.post(
        history, snapshot_payload(account_id, date="2026-03-01"), format="json"
    ).status_code == (201 if writable else 403)
    snapshot = f"{history}/{account_id}/{MONTH_CLOSE}"
    assert client.patch(snapshot, {"value": 400}, format="json").status_code == (
        200 if writable else 403
    )
    assert client.delete(snapshot).status_code == (200 if writable else 403)
    assert client.delete(detail).status_code == (200 if writable else 403)


def test_shared_visibility_and_permissions(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(
        name="Synthetic donor", slug="balance-donor", base_currency="EUR"
    )
    source = make_section(donor)
    item = Account.objects.create(
        workspace=donor, section=source, name="Synthetic shared", kind=Account.Kind.SAVINGS
    )
    share = AssetShare.objects.create(
        target=section.workspace, target_section=section, account=item
    )
    unrelated = make_section(section.workspace, "unrelated")
    assert client.get(accounts_url(source)).status_code == 404
    assert client.get(history_url(source)).status_code == 404
    assert client.get(accounts_url(unrelated)).json() == []
    assert client.get(history_url(unrelated)).json() == []
    path = accounts_url(section)
    history = history_url(section)
    detail = f"{path}/{item.pk}"
    snapshot = f"{history}/{item.pk}/{MONTH_CLOSE}"
    row = client.get(path).json()[0]
    assert row["section_id"] == str(section.pk)
    assert row["workspace_id"] == str(donor.pk)
    assert row["workspace_name"] == donor.name
    assert row["is_shared"] is True
    assert row["can_edit"] is row["can_delete"] is False
    assert client.patch(detail, {"name": "Updated"}, format="json").status_code == 403
    assert client.post(history, snapshot_payload(str(item.pk)), format="json").status_code == 403
    assert client.patch(snapshot, {"value": 400}, format="json").status_code == 403
    assert client.delete(snapshot).status_code == 403

    share.access = AssetShare.Access.EDIT
    share.save(update_fields=("access",))
    row = client.get(path).json()[0]
    assert row["can_edit"] is True and row["can_delete"] is False
    assert client.patch(detail, {"name": "Updated"}, format="json").status_code == 200
    assert client.delete(detail).status_code == 403
    assert client.post(history, snapshot_payload(str(item.pk)), format="json").status_code == 201
    assert client.patch(snapshot, {"value": 400}, format="json").status_code == 200
    assert client.get(history).json()[0]["value"] == "400.00000000"

    Workspace.objects.filter(pk=donor.pk).update(base_currency="USD")
    assert client.get(path).json() == client.get(history).json() == []
    assert client.delete(snapshot).status_code == 404
    Workspace.objects.filter(pk=donor.pk).update(base_currency="EUR", archived_at=timezone.now())
    assert client.get(path).json() == client.get(history).json() == []

    Workspace.objects.filter(pk=donor.pk).update(archived_at=None)
    assert client.delete(snapshot).status_code == 200
    item.refresh_from_db()
    assert item.section_id == source.pk and item.name == "Updated"


def test_edit_share_inherits_owning_section_write_rules(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(name="Synthetic donor", slug="rules-donor")
    source = make_section(donor, config={"allow_contributions": False})
    item = Account.objects.create(
        workspace=donor, section=source, name="Synthetic shared", kind=Account.Kind.SAVINGS
    )
    AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        account=item,
        access=AssetShare.Access.EDIT,
    )
    accounts = accounts_url(section)
    history = history_url(section)
    detail = f"{accounts}/{item.pk}"
    snapshot = f"{history}/{item.pk}/{MONTH_CLOSE}"
    row = client.get(accounts).json()[0]
    assert row["can_edit"] is True and row["allow_contributions"] is False
    assert (
        client.post(
            history, snapshot_payload(str(item.pk), contribution="1"), format="json"
        ).status_code
        == 400
    )
    valid = client.post(history, snapshot_payload(str(item.pk)), format="json")
    assert valid.status_code == 201
    assert valid.json()["contribution"] == "0.00000000"
    assert client.patch(snapshot, {"contribution": "-1"}, format="json").status_code == 400

    source.archived_at = timezone.now()
    source.save(update_fields=("archived_at",))
    row = client.get(accounts).json()[0]
    assert row["can_edit"] is row["allow_contributions"] is False
    assert client.patch(detail, {"name": "Changed"}, format="json").status_code == 409
    assert (
        client.post(
            history, snapshot_payload(str(item.pk), date="2026-03-01"), format="json"
        ).status_code
        == 409
    )
    assert client.patch(snapshot, {"value": "666"}, format="json").status_code == 409
    assert client.delete(snapshot).status_code == 409
    assert client.get(history).json() == [valid.json()]


def test_shared_snapshot_write_locks_workspaces_before_account(
    api_session: tuple[APIClient, User], section: WorkspaceSection, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(name="Synthetic donor", slug="lock-donor")
    source = make_section(donor)
    item = Account.objects.create(
        workspace=donor, section=source, name="Synthetic shared", kind=Account.Kind.SAVINGS
    )
    AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        account=item,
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
        response = client.post(history_url(section), snapshot_payload(str(item.pk)), format="json")
    assert response.status_code == 201, response.data
    assert locks == [(Workspace, ()), (Account, ("self",))]
    if connection.vendor == "postgresql":
        assert len(statements) == 2
        (workspace_sql, workspace_ids), (account_sql, _) = statements
        assert "ORDER BY 1 ASC FOR NO KEY UPDATE" in workspace_sql
        assert set(map(str, workspace_ids)) == {str(donor.pk), str(section.workspace_id)}
        assert account_sql.endswith(f'FOR UPDATE OF "{Account._meta.db_table}"')


def test_history_converts_missing_base_amounts_in_owner_scope(
    api_session: tuple[APIClient, User], section: WorkspaceSection, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(name="Synthetic donor", slug="history-donor")
    source = make_section(donor)
    item = Account.objects.create(
        workspace=donor,
        section=source,
        name="Synthetic shared",
        currency="USD",
        kind=Account.Kind.SAVINGS,
    )
    AssetShare.objects.create(target=section.workspace, target_section=section, account=item)
    earlier = AccountSnapshot.objects.create(
        account=item,
        date=date(2026, 1, 31),
        currency="USD",
        value=200,
        contribution=40,
        earnings=5,
        base_value=160,
    )
    AccountSnapshot.objects.create(
        account=item,
        date=date(2026, 2, 28),
        currency="USD",
        value=250,
        contribution=50,
        earnings=15,
    )
    for owner, rate in ((donor, Decimal("0.8")), (section.workspace, Decimal("0.9"))):
        WorkspaceFxOverride.objects.create(
            workspace=owner,
            quote_currency="USD",
            base_currency="EUR",
            rate_date=earlier.date,
            rate=rate,
        )

    def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise fx.CurrencyConversionError("Synthetic missing exchange rate")

    monkeypatch.setattr(fx, "_fetch_pair_rate", unavailable)
    rows = client.get(history_url(section)).json()
    base_fields = ("base_value", "base_contribution", "base_earnings")
    assert [tuple(row[key] for key in base_fields) for row in rows] == [
        (160, 32, 4),
        (None, None, None),
    ]
    earlier.refresh_from_db()
    assert earlier.base_contribution is earlier.base_earnings is None


def test_invalid_and_archived_sections(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    other = make_section(section.workspace, "wrong-engine", engine="cashflow_projects")
    fake_id = uuid4()
    for path in (accounts_url(other), history_url(other)):
        assert client.get(path).status_code == 400
        assert client.post(path, {}, format="json").status_code == 400
    assert client.patch(f"{accounts_url(other)}/{fake_id}", {}, format="json").status_code == 400
    assert client.delete(f"{history_url(other)}/{fake_id}/{MONTH_CLOSE}").status_code == 400

    account_id = create_account(client, section)["id"]
    path = accounts_url(section)
    history = history_url(section)
    assert client.post(history, snapshot_payload(account_id), format="json").status_code == 201
    section.archived_at = timezone.now()
    section.save(update_fields=("archived_at",))
    detail = f"{path}/{account_id}"
    snapshot = f"{history}/{account_id}/{MONTH_CLOSE}"
    row = client.get(path).json()[0]
    assert row["can_edit"] is row["can_delete"] is False
    assert len(client.get(history).json()) == 1
    assert client.post(path, {"name": "Another"}, format="json").status_code == 409
    assert client.patch(detail, {"name": "Updated"}, format="json").status_code == 409
    assert client.delete(detail).status_code == 409
    assert client.post(history, snapshot_payload(account_id), format="json").status_code == 409
    assert client.patch(snapshot, {"value": 400}, format="json").status_code == 409
    assert client.delete(snapshot).status_code == 409
    assert client.get(f"/api/sections/{fake_id}/accounts").status_code == 404


def test_metadata_patch_preserves_fields_from_newer_account_state(
    api_session: tuple[APIClient, User], section: WorkspaceSection, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api_session
    account_id = create_account(client, section)["id"]
    destination = make_section(section.workspace, "destination")
    original_save: Callable[..., None] = Account.save

    def stale_save(item: Account, *args: Any, **kwargs: Any) -> None:
        assert set(kwargs["update_fields"]) == {"name", "updated_at"}
        Account.objects.filter(pk=item.pk).update(
            section=destination, provider_label="New provider"
        )
        original_save(item, *args, **kwargs)

    monkeypatch.setattr(Account, "save", stale_save)
    response = client.patch(
        f"{accounts_url(section)}/{account_id}", {"name": "Updated"}, format="json"
    )
    assert response.status_code == 200, response.data
    current = Account.objects.get(pk=account_id)
    assert current.section_id == destination.pk
    assert current.tracking_mode == Account.TrackingMode.BALANCE
    assert current.name == "Updated" and current.provider_label == "New provider"


def test_balance_openapi_contract(api_session: tuple[APIClient, User]) -> None:
    client, _ = api_session
    response = client.get("/api/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    paths = schema["paths"]
    components = schema["components"]["schemas"]

    def resolve(node: dict[str, Any]) -> Any:
        return components[node["$ref"].split("/")[-1]]

    for collection, required_fields, row_type in (
        (SECTION_ACCOUNTS, {"name"}, "SectionAccount"),
        (SECTION_HISTORY, {"account_id", "date", "value"}, "BalanceSnapshotResponse"),
    ):
        detail = f"{collection}/{{account_id}}"
        if collection == SECTION_HISTORY:
            detail += "/{value_date}"
        assert set(paths[collection]) == {"get", "post"}
        assert set(paths[detail]) == {"patch", "delete"}
        get, post = (paths[collection][method] for method in ("get", "post"))
        patch = paths[detail]["patch"]
        post_schema = post["requestBody"]["content"]["application/json"]["schema"]
        patch_schema = patch["requestBody"]["content"]["application/json"]["schema"]
        for variant in post_schema.get("anyOf", [post_schema]):
            assert set(resolve(variant)["required"]) == required_fields
        for variant in patch_schema.get("anyOf", [patch_schema]):
            assert "required" not in resolve(variant)
        assert get["responses"]["200"]["content"]["application/json"]["schema"]["items"][
            "$ref"
        ].endswith(f"/{row_type}")
        assert post["responses"]["201"]["content"]["application/json"]["schema"]["$ref"].endswith(
            f"/{row_type}"
        )
        assert {"400", "403", "404", "409"} <= set(patch["responses"])
        params = {param["name"]: param["schema"].get("format") for param in patch["parameters"]}
        assert params["section_id"] == params["account_id"] == "uuid"
        if collection == SECTION_ACCOUNTS:
            assert components[row_type]["discriminator"]["mapping"] == {
                "balance": "#/components/schemas/BalanceAccountResponse",
                "traded": "#/components/schemas/TradedAccountResponse",
            }
        if collection == SECTION_HISTORY:
            assert params["value_date"] == "date"
            assert "Edit the existing close" in post["responses"]["409"]["description"]
            snapshot = components[row_type]["properties"]
            assert all(
                snapshot[field]["type"] == "string"
                for field in ("value", "contribution", "earnings")
            )
        else:
            assert (
                components["BalanceAccountResponse"]["properties"]["allow_contributions"]["type"]
                == "boolean"
            )
