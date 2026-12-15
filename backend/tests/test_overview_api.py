"""Focused API tests for the aggregated GET /api/overview endpoint."""

from __future__ import annotations

from typing import Any

import pytest
from apps.api import overview_views
from apps.api.overview_queries import _overview_calculation
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceMembership
from apps.workspaces.services import provision_personal_workspace
from rest_framework.request import Request
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def _user_client(
    email: str,
    *,
    workspace: Workspace | None = None,
    role: str = WorkspaceMembership.Role.VIEWER,
) -> APIClient:
    user = User.objects.create_user(email=email, password="synthetic-password")
    if workspace is None:
        provision_personal_workspace(user)
    else:
        WorkspaceMembership.objects.create(workspace=workspace, user=user, role=role)
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_overview_contract_matches_legacy_endpoints_and_export(
    api_context: tuple[APIClient, User],
) -> None:
    client, _user = api_context

    overview_response = client.get("/api/overview")
    summary_response = client.get("/api/summary")
    history_response = client.get("/api/net-worth-history")
    export_response = client.get("/api/account/export")

    assert overview_response.status_code == 200
    assert summary_response.status_code == 200
    assert history_response.status_code == 200
    assert export_response.status_code == 200

    payload = overview_response.json()
    assert set(payload) == {"summary", "history"}
    assert payload["summary"] == summary_response.json()
    assert payload["history"] == history_response.json()
    assert export_response.json()["summary"] == payload["summary"]
    assert client.post("/api/overview").status_code == 405


def test_overview_invokes_overview_calculation_once_per_get(
    snapshot_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _user = snapshot_context
    calls: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    def tracked(request: Request) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        result = _overview_calculation(request)
        calls.append(result)
        return result

    monkeypatch.setattr(overview_views, "_overview_calculation", tracked)

    first = client.get("/api/overview")
    assert first.status_code == 200
    assert len(calls) == 1
    assert first.json() == {"summary": calls[0][0], "history": calls[0][1]}

    second = client.get("/api/overview")
    assert second.status_code == 200
    assert len(calls) == 2


def test_overview_requires_authentication_and_allows_viewer(
    api_session: tuple[APIClient, User],
) -> None:
    _owner_client, owner = api_session
    workspace = owner.memberships.get().workspace

    assert APIClient().get("/api/overview").status_code in {401, 403}

    viewer_client = _user_client("viewer@example.com", workspace=workspace)
    response = viewer_client.get("/api/overview")
    assert response.status_code == 200
    assert set(response.json()) == {"summary", "history"}


@pytest.mark.usefixtures("portfolio_context")
def test_overview_respects_summary_preferences_and_workspace_isolation(
    snapshot_context: tuple[APIClient, User],
) -> None:
    client, owner = snapshot_context
    primary_workspace = owner.memberships.get().workspace

    initial = client.get("/api/overview")
    assert initial.status_code == 200
    initial_data = initial.json()
    assert initial_data["summary"]["summary_sources"] == [
        "savings",
        "manual_investments",
        "crowdfunding",
    ]
    assert initial_data["summary"]["net_worth"] == 1500.0
    assert initial_data["history"][-1]["total"] == 1500.0

    saved = client.patch(
        "/api/auth/preferences",
        {"summary_sources": ["manual_assets"]},
        format="json",
    )
    assert saved.status_code == 200

    updated = client.get("/api/overview")
    assert updated.status_code == 200
    updated_data = updated.json()
    assert updated_data["summary"]["summary_sources"] == ["manual_assets"]
    assert updated_data["summary"]["summary_sources_scope"] == "personal"
    assert updated_data["summary"]["net_worth"] == 100.0
    assert updated_data["history"][-1]["total"] == 100.0
    assert updated_data["history"][-1]["source_totals"]["manual_assets"] == 100.0
    assert updated_data["summary"] == client.get("/api/summary").json()
    assert updated_data["history"] == client.get("/api/net-worth-history").json()

    viewer_overview = (
        _user_client("pref-viewer@example.com", workspace=primary_workspace)
        .get("/api/overview")
        .json()
    )
    assert viewer_overview["summary"]["net_worth"] == 1500.0
    assert viewer_overview["summary"]["summary_sources_scope"] == "installation"

    second_workspace = Workspace.objects.create(name="Synthetic Second", slug="overview-second")
    WorkspaceMembership.objects.create(
        workspace=second_workspace, user=owner, role=WorkspaceMembership.Role.OWNER
    )
    switched = client.put(
        "/api/workspaces/current", {"workspace_id": str(second_workspace.pk)}, format="json"
    )
    assert switched.status_code == 200
    second_overview = client.get("/api/overview").json()
    assert second_overview["summary"]["summary_sources_scope"] == "installation"
    assert second_overview["summary"]["net_worth"] == 0.0
    assert second_overview["history"] == []

    outsider_overview = _user_client("outsider@example.com").get("/api/overview").json()
    assert outsider_overview["summary"]["net_worth"] == 0.0
    assert outsider_overview["history"] == []
