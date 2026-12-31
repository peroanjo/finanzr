from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, cast
from uuid import UUID

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.middleware.csrf import get_token
from django.utils import translation
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.context import active_membership
from apps.api.request_data import payload, percentage_rate
from apps.api.schemas.auth import InstallationPreferencesRequestSerializer
from apps.api.session_projection import user_payload
from apps.audit.models import AuditEvent
from apps.common.i18n import (
    activate_request_language,
    effective_language,
    installation_language,
    normalize_language,
)
from apps.common.models import InstallationSettings
from apps.common.section_preferences import (
    EffectiveSectionPreference,
    effective_overview_sections,
    effective_portfolio_sections,
    save_overview_section_preference,
    save_portfolio_section_preference,
)
from apps.common.summary_preferences import normalize_summary_sources
from apps.market_data.locking import lock_logical_keys
from apps.users.models import User
from apps.workspaces import services
from apps.workspaces.models import Workspace, WorkspaceMembership
from apps.workspaces.section_templates import STARTER_KITS


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def csrf(request: Request) -> Response:
    return Response({"csrfToken": get_token(request)})


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@csrf_protect
def setup_view(request: Request) -> Response:
    if request.method == "GET":
        return Response({"needs_setup": not User.objects.exists()})

    data = payload(request)
    with transaction.atomic():
        lock_logical_keys(("installation:initial_setup",))
        installation_row = InstallationSettings.load()
        installation = InstallationSettings.objects.select_for_update().get(pk=installation_row.pk)
        if User.objects.exists():
            return Response(
                {"error": _("Initial setup has already been completed")},
                status=409,
            )

        display_name = str(data.get("display_name", "")).strip()
        if not display_name:
            return Response({"error": _("Enter a name")}, status=400)
        if len(display_name) > 120:
            return Response(
                {"error": _("The display name cannot exceed 120 characters")},
                status=400,
            )

        email = str(data.get("email", "")).strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            return Response({"error": _("Enter a valid email address")}, status=400)

        raw_currency = data.get("base_currency", "EUR")
        base_currency = (
            "EUR"
            if raw_currency is None or str(raw_currency).strip() == ""
            else str(raw_currency).strip().upper()
        )
        if not re.fullmatch(r"[A-Z]{3}", base_currency):
            return Response(
                {"error": _("Currency codes must contain exactly three letters")},
                status=400,
            )

        language: str | None = None
        if "language" in data and data.get("language") not in (None, ""):
            language = normalize_language(data.get("language"))
            if language is None:
                return Response({"error": _("The language is not valid")}, status=400)

        password = str(data.get("password", ""))
        confirmation = str(data.get("password_confirmation", ""))
        if password != confirmation:
            return Response({"error": _("The passwords do not match")}, status=400)
        if len(password) < 12:
            return Response(
                {"error": _("The password must be at least 12 characters long")},
                status=400,
            )
        candidate = User(email=email, display_name=display_name, role=User.Role.ADMIN)
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            return Response({"error": " ".join(exc.messages)}, status=400)

        if language is not None and installation.default_language != language:
            installation.default_language = language
            installation.save(update_fields=("default_language", "updated_at"))
            request.finanzr_default_language = language  # type: ignore[attr-defined]

        user = User.objects.create_user(
            email=email,
            password=password,
            display_name=display_name,
            role=User.Role.ADMIN,
        )
        membership = services.provision_personal_workspace(user, base_currency=base_currency)
        AuditEvent.objects.create(
            workspace=membership.workspace,
            actor=user,
            event_type="installation.setup_completed",
            object_type="user",
            object_id=user.id,
            metadata={
                "email": user.email,
                "base_currency": membership.workspace.base_currency,
            },
        )

    login(request, user)
    activate_request_language(request, effective_language(user, request))
    request.session["active_workspace_id"] = str(membership.workspace_id)
    return Response({**user_payload(user, request), "csrfToken": get_token(request)}, status=201)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@csrf_protect
def login_view(request: Request) -> Response:
    data = payload(request)
    user = authenticate(request, email=data.get("email", ""), password=data.get("password", ""))
    if user is None:
        return Response({"error": _("Incorrect email or password")}, status=400)
    login(request, user)
    activate_request_language(request, effective_language(user, request))
    membership = WorkspaceMembership.objects.filter(user=user).first()
    if membership:
        request.session["active_workspace_id"] = str(membership.workspace_id)
    return Response({**user_payload(user, request), "csrfToken": get_token(request)})


@api_view(["POST"])
def logout_view(request: Request) -> Response:
    logout(request)
    return Response({"ok": True})


@api_view(["GET"])
def me(request: Request) -> Response:
    active_membership(request)
    return Response(user_payload(cast(User, request.user), request))


def _update_section_preferences(
    user: User,
    workspace: Workspace,
    data: dict[str, Any],
    prefix: str,
    effective: Callable[[User, Workspace], EffectiveSectionPreference],
    save: Callable[[User, Workspace, tuple[UUID, ...] | None, bool], None],
) -> None:
    ids_key = f"{prefix}_section_ids"
    manual_key = f"{prefix}_include_manual_assets"
    if ids_key not in data and manual_key not in data:
        return
    current = effective(user, workspace)
    include_manual = data.get(manual_key, current.include_manual_assets)
    if not isinstance(include_manual, bool):
        raise ValidationError(_("Include manual assets must be a boolean"))
    ids = current.included_section_ids
    if ids_key in data:
        requested = data[ids_key]
        if requested is None:
            save(user, workspace, None, include_manual)
            return
        if not isinstance(requested, list) or not all(isinstance(item, str) for item in requested):
            raise ValidationError(_("Section IDs must be a list of UUIDs"))
        try:
            ids = tuple(UUID(item) for item in requested)
        except ValueError as exc:
            raise ValidationError(_("Section IDs must be a list of UUIDs")) from exc
        valid_ids = set(
            workspace.sections.filter(pk__in=ids, archived_at__isnull=True).values_list(
                "pk", flat=True
            )
        )
        if valid_ids != set(ids):
            raise ValidationError(_("Select active sections from the current workspace"))
    save(user, workspace, ids, include_manual)


@api_view(["PATCH"])
def update_preferences(request: Request) -> Response:
    user = cast(User, request.user)
    data = payload(request)
    section_fields = {
        "overview_section_ids",
        "overview_include_manual_assets",
        "portfolio_section_ids",
        "portfolio_include_manual_assets",
    }
    has_section_changes = bool(section_fields & data.keys())
    if not has_section_changes and "language" not in data and "summary_sources" not in data:
        return Response({"error": _("You must provide a preference")}, status=400)
    if user.role == User.Role.DEMO and (has_section_changes or "summary_sources" in data):
        return Response({"error": _("The demo account is read-only")}, status=403)
    language: str | None = None
    if "language" in data:
        raw_language = data.get("language")
        language = (
            "" if raw_language is None or raw_language == "" else normalize_language(raw_language)
        )
        if language is None:
            return Response({"error": _("The language is not valid")}, status=400)
    summary_sources: list[str] | None = None
    if "summary_sources" in data:
        raw_sources = data.get("summary_sources")
        if raw_sources is not None:
            try:
                summary_sources = normalize_summary_sources(raw_sources)
            except ValidationError as exc:
                return Response(
                    {
                        "error": exc.messages[0]
                        if exc.messages
                        else _("The selected summary source is not valid")
                    },
                    status=400,
                )
    current = (
        active_membership(request).workspace
        if has_section_changes or "summary_sources" in data
        else None
    )
    try:
        with transaction.atomic():
            if has_section_changes and current is not None:
                current = Workspace.objects.select_for_update().get(pk=current.pk)
            services.update_preferences(
                user=user,
                language=language,
                workspace=current if "summary_sources" in data else None,
                summary_sources=summary_sources,
            )
            if has_section_changes and current is not None:
                _update_section_preferences(
                    user,
                    current,
                    data,
                    "overview",
                    effective_overview_sections,
                    save_overview_section_preference,
                )
                _update_section_preferences(
                    user,
                    current,
                    data,
                    "portfolio",
                    effective_portfolio_sections,
                    save_portfolio_section_preference,
                )
    except ValidationError as exc:
        return Response({"error": exc.messages[0]}, status=400)
    if language is not None:
        activate_request_language(request, effective_language(user, request))
    return Response(user_payload(user, request))


@api_view(["GET", "PATCH"])
@permission_classes([AllowAny])
def update_installation_preferences(request: Request) -> Response:
    installation = InstallationSettings.load()
    if request.method == "GET":
        return Response(
            {
                "default_language": installation_language(request),
                "default_crowdfunding_tax_rate": float(installation.default_crowdfunding_tax_rate),
            }
        )
    user = cast(User, request.user)
    if not user.is_authenticated or user.role != User.Role.ADMIN:
        return Response(
            {"error": _("Only an administrator can change the installation settings")},
            status=403,
        )
    data = payload(request)
    if (
        not isinstance(request.data, dict)
        or data.keys() - InstallationPreferencesRequestSerializer().fields.keys()
    ):
        return Response({"error": _("Invalid installation preference")}, status=400)
    fields_to_update = ["updated_at"]
    if "default_language" in data:
        language = normalize_language(data.get("default_language"))
        if language is None:
            return Response({"error": _("The default language is not valid")}, status=400)
        installation.default_language = language
        fields_to_update.append("default_language")
        request.finanzr_default_language = language  # type: ignore[attr-defined]
        activate_request_language(request, effective_language(user, request))
    if "default_crowdfunding_tax_rate" in data:
        try:
            tax_rate = percentage_rate(data["default_crowdfunding_tax_rate"])
        except ValueError as exc:
            return Response({"error": str(exc)}, status=400)
        installation.default_crowdfunding_tax_rate = tax_rate
        fields_to_update.append("default_crowdfunding_tax_rate")
    if "default_summary_sources" in data:
        try:
            installation.default_summary_sources = normalize_summary_sources(
                data["default_summary_sources"]
            )
        except ValidationError as exc:
            return Response(
                {
                    "error": exc.messages[0]
                    if exc.messages
                    else _("The selected summary source is not valid")
                },
                status=400,
            )
        fields_to_update.append("default_summary_sources")
    if "default_starter_kit" in data:
        kit = data["default_starter_kit"]
        if not isinstance(kit, str) or kit not in STARTER_KITS:
            return Response({"error": _("The starter kit is not valid")}, status=400)
        installation.default_starter_kit = kit
        fields_to_update.append("default_starter_kit")
    with transaction.atomic():
        installation.save(update_fields=fields_to_update)
    return Response(
        {
            "default_language": installation.default_language,
            **(
                {"default_starter_kit": installation.default_starter_kit}
                if "default_starter_kit" in data
                else {}
            ),
            "default_crowdfunding_tax_rate": float(installation.default_crowdfunding_tax_rate),
            "language": request.LANGUAGE_CODE,
        }
    )


@api_view(["PATCH"])
def update_account(request: Request) -> Response:
    user = cast(User, request.user)
    data = payload(request)
    if not user.check_password(str(data.get("current_password", ""))):
        return Response({"error": _("The current password is incorrect")}, status=400)
    email = str(data.get("email", "")).strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return Response({"error": _("Enter a valid email address")}, status=400)
    if User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
        return Response(
            {"error": _("An account with this email address already exists")}, status=409
        )
    display_name = str(data.get("display_name", user.display_name)).strip()
    if len(display_name) > 120:
        return Response({"error": _("The display name cannot exceed 120 characters")}, status=400)
    user.email = email
    user.display_name = display_name
    user.save(update_fields=("email", "display_name"))
    return Response(user_payload(user, request))


@api_view(["POST"])
def change_password(request: Request) -> Response:
    user = cast(User, request.user)
    data = payload(request)
    if not user.check_password(str(data.get("current_password", ""))):
        return Response({"error": _("The current password is incorrect")}, status=400)
    password = str(data.get("password", ""))
    if password != str(data.get("password_confirmation", "")):
        return Response({"error": _("The new passwords do not match")}, status=400)
    if len(password) < 12:
        return Response(
            {"error": _("The password must be at least 12 characters long")}, status=400
        )
    try:
        validate_password(password, user=user)
    except ValidationError as exc:
        return Response({"error": " ".join(exc.messages)}, status=400)
    user.set_password(password)
    user.save(update_fields=("password",))
    update_session_auth_hash(request._request, user)
    return Response({"ok": True})


@api_view(["PUT"])
def select_workspace(request: Request) -> Response:
    user = cast(User, request.user)
    membership = WorkspaceMembership.objects.filter(
        user=user,
        workspace_id=str(payload(request).get("workspace_id", "")),
        workspace__archived_at__isnull=True,
    ).first()
    if not membership:
        return Response({"error": _("Workspace not available")}, status=404)
    request.session["active_workspace_id"] = str(membership.workspace_id)
    return Response(user_payload(user, request))


@api_view(["POST"])
def invite(request: Request) -> Response:
    membership = active_membership(request)
    if membership.role != WorkspaceMembership.Role.OWNER or membership.workspace.is_personal:
        return Response({"error": _("Only the owner can send invitations")}, status=403)
    data = payload(request)
    try:
        invitation, raw_token = services.create_invitation(
            actor=membership,
            email=str(data.get("email", "")),
            role=str(data.get("role", WorkspaceMembership.Role.VIEWER)),
        )
    except services.InvitationPermissionDenied:
        return Response({"error": _("Only the owner can send invitations")}, status=403)
    except services.InvalidInvitationRole:
        return Response({"error": _("Invalid role")}, status=400)
    except ValidationError:
        return Response({"error": _("Enter a valid email address")}, status=400)
    except services.AlreadyWorkspaceMember:
        return Response({"error": _("Already a member")}, status=409)
    return Response(
        {"id": str(invitation.id), "token": raw_token, "expires_at": invitation.expires_at},
        status=201,
    )


@api_view(["POST"])
@transaction.atomic
def accept_invitation(request: Request) -> Response:
    user = cast(User, request.user)
    try:
        membership = services.accept_invitation(
            user=user, raw_token=str(payload(request).get("token", ""))
        )
    except services.InvalidInvitation:
        return Response({"error": _("The invitation is invalid or has expired")}, status=400)
    request.session["active_workspace_id"] = str(membership.workspace_id)
    return Response(user_payload(user, request))


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def password_reset_request(request: Request) -> Response:
    user = User.objects.filter(email__iexact=payload(request).get("email", "")).first()
    if user:
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        with translation.override(effective_language(user, request)):
            send_mail(
                _("Reset your Finanzr password"),
                _("Use this link to reset it: %(url)s") % {"url": f"/reset-password/{uid}/{token}"},
                None,
                [user.email],
            )
    return Response({"ok": True})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def password_reset_confirm(request: Request) -> Response:
    data = payload(request)
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(data.get("uid", ""))))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        return Response({"error": _("Invalid link")}, status=400)
    if not default_token_generator.check_token(user, str(data.get("token", ""))):
        return Response({"error": _("Invalid link")}, status=400)
    password = str(data.get("password", ""))
    if len(password) < 12:
        return Response(
            {"error": _("The password must be at least 12 characters long")}, status=400
        )
    user.set_password(password)
    user.save(update_fields=("password",))
    return Response({"ok": True})
