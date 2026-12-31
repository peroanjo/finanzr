from __future__ import annotations

import pytest
from apps.audit.models import AuditEvent
from apps.common.models import InstallationSettings
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceMembership
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_setup_status_reports_true_only_when_no_users_exist() -> None:
    client = APIClient()

    fresh = client.get("/api/auth/setup")
    assert fresh.status_code == 200
    assert fresh.json() == {"needs_setup": True}

    User.objects.create_user(
        email="demo@example.test",
        password="a-safe-demo-password-2026",
        role=User.Role.DEMO,
    )

    with_demo = client.get("/api/auth/setup")
    assert with_demo.status_code == 200
    assert with_demo.json() == {"needs_setup": False}


@pytest.mark.django_db
def test_setup_requires_csrf_token_and_creates_first_admin_with_session() -> None:
    client = APIClient(enforce_csrf_checks=True)

    rejected = client.post(
        "/api/auth/setup",
        {
            "display_name": "Ada Lovelace",
            "email": "ada@example.test",
            "base_currency": "USD",
            "password": "a-very-safe-admin-password-2026",
            "password_confirmation": "a-very-safe-admin-password-2026",
            "language": "en",
        },
        format="json",
    )
    assert rejected.status_code == 403
    assert not User.objects.exists()

    token = client.get("/api/auth/csrf").json()["csrfToken"]
    created = client.post(
        "/api/auth/setup",
        {
            "display_name": "Ada Lovelace",
            "email": "ADA@example.test",
            "base_currency": "usd",
            "password": "a-very-safe-admin-password-2026",
            "password_confirmation": "a-very-safe-admin-password-2026",
            "language": "en",
        },
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert created.status_code == 201
    body = created.json()
    assert body["email"] == "ada@example.test"
    assert body["display_name"] == "Ada Lovelace"
    assert body["role"] == User.Role.ADMIN
    assert body["language"] == "en"
    assert body["default_language"] == "en"
    assert body["needs_onboarding"] is True
    assert isinstance(body["csrfToken"], str) and body["csrfToken"]
    assert len(body["workspaces"]) == 1
    assert body["workspaces"][0]["base_currency"] == "USD"
    assert body["workspaces"][0]["role"] == WorkspaceMembership.Role.OWNER
    assert body["workspaces"][0]["name"] == "Ada Lovelace"

    assert InstallationSettings.load().default_language == "en"
    user = User.objects.get(email="ada@example.test")
    assert user.role == User.Role.ADMIN
    workspace = Workspace.objects.get(pk=body["active_workspace_id"])
    assert workspace.is_personal is True
    assert workspace.base_currency == "USD"
    assert AuditEvent.objects.filter(
        workspace=workspace,
        actor=user,
        event_type="installation.setup_completed",
    ).exists()

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.test"

    status_after = client.get("/api/auth/setup")
    assert status_after.status_code == 200
    assert status_after.json() == {"needs_setup": False}


@pytest.mark.django_db
def test_setup_rejects_second_submission_and_demo_only_installations() -> None:
    client = APIClient()
    User.objects.create_user(
        email="demo@example.test",
        password="a-safe-demo-password-2026",
        role=User.Role.DEMO,
    )

    response = client.post(
        "/api/auth/setup",
        {
            "display_name": "Intruder",
            "email": "intruder@example.test",
            "base_currency": "EUR",
            "password": "a-very-safe-admin-password-2026",
            "password_confirmation": "a-very-safe-admin-password-2026",
        },
        format="json",
        HTTP_ACCEPT_LANGUAGE="es-ES",
    )

    assert response.status_code == 409
    assert response.json()["error"] == "La configuración inicial ya se ha completado"
    assert User.objects.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("overrides", "expected_en", "expected_es"),
    [
        ({"display_name": "   "}, "Enter a name", "Introduce un nombre"),
        (
            {"display_name": "A" * 121},
            "The display name cannot exceed 120 characters",
            "El nombre visible no puede superar los 120 caracteres",
        ),
        (
            {"email": "not-an-email"},
            "Enter a valid email address",
            "Introduce un correo electrónico válido",
        ),
        (
            {"base_currency": "EURO"},
            "Currency codes must contain exactly three letters",
            "Los códigos de divisa deben contener exactamente tres letras",
        ),
        (
            {"language": "fr"},
            "The language is not valid",
            "El idioma no es válido",
        ),
        (
            {"password_confirmation": "different-password-2026"},
            "The passwords do not match",
            "Las contraseñas no coinciden",
        ),
        (
            {"password": "short", "password_confirmation": "short"},
            "The password must be at least 12 characters long",
            "La contraseña debe tener al menos 12 caracteres",
        ),
    ],
)
def test_setup_validates_payload_in_english_and_spanish(
    overrides: dict[str, object],
    expected_en: str,
    expected_es: str,
) -> None:
    client = APIClient()
    base_payload: dict[str, object] = {
        "display_name": "Synthetic Admin",
        "email": "admin@example.test",
        "base_currency": "EUR",
        "password": "a-very-safe-admin-password-2026",
        "password_confirmation": "a-very-safe-admin-password-2026",
    }
    payload = {**base_payload, **overrides}

    en_response = client.post(
        "/api/auth/setup",
        payload,
        format="json",
        HTTP_ACCEPT_LANGUAGE="en",
    )
    es_response = client.post(
        "/api/auth/setup",
        payload,
        format="json",
        HTTP_ACCEPT_LANGUAGE="es-ES",
    )

    assert en_response.status_code == 400
    assert en_response.json()["error"] == expected_en
    assert es_response.status_code == 400
    assert es_response.json()["error"] == expected_es
    assert not User.objects.exists()
