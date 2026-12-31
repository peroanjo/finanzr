from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from apps.common.models import SummaryPreference
from apps.common.summary_preferences import normalize_summary_sources
from apps.users.models import User

from .models import Workspace, WorkspaceInvitation, WorkspaceMembership
from .section_services import classic_section_ids_by_source, unplaced_legacy_sources


class InvitationPermissionDenied(Exception):
    """The actor cannot send invitations for this workspace."""


class InvalidInvitationRole(Exception):
    """An invitation can only grant the editor or viewer role."""


class AlreadyWorkspaceMember(Exception):
    """The recipient already belongs to this workspace."""


class InvalidInvitation(Exception):
    """The token cannot be redeemed by this user."""


@transaction.atomic
def provision_personal_workspace(user: User, *, base_currency: str = "EUR") -> WorkspaceMembership:
    """Create the private workspace that belongs to a newly provisioned user."""
    slug = f"personal-{user.id.hex}"
    existing = (
        WorkspaceMembership.objects.select_related("workspace")
        .filter(user=user, workspace__slug=slug)
        .first()
    )
    if existing is not None:
        if existing.role != WorkspaceMembership.Role.OWNER:
            existing.role = WorkspaceMembership.Role.OWNER
            existing.save(update_fields=("role",))
        return existing

    workspace = Workspace.objects.create(
        name=user.display_name.strip() or user.email,
        slug=slug,
        base_currency=base_currency,
        is_personal=True,
    )
    return WorkspaceMembership.objects.create(
        workspace=workspace,
        user=user,
        role=WorkspaceMembership.Role.OWNER,
    )


def create_invitation(
    *, actor: WorkspaceMembership, email: str, role: str
) -> tuple[WorkspaceInvitation, str]:
    """Issue a token or replace the recipient's pending invitation."""
    workspace = actor.workspace
    if actor.role != WorkspaceMembership.Role.OWNER or workspace.is_personal:
        raise InvitationPermissionDenied
    if role not in {WorkspaceMembership.Role.EDITOR, WorkspaceMembership.Role.VIEWER}:
        raise InvalidInvitationRole
    email = email.strip()
    validate_email(email)
    if workspace.memberships.filter(user__email__iexact=email).exists():
        raise AlreadyWorkspaceMember

    raw_token = secrets.token_urlsafe(32)
    invitation, _ = WorkspaceInvitation.objects.update_or_create(
        workspace=workspace,
        email=email.lower(),
        accepted_at__isnull=True,
        defaults={
            "role": role,
            "token_hash": hashlib.sha256(raw_token.encode()).hexdigest(),
            "invited_by_id": actor.user_id,
            "expires_at": timezone.now() + timedelta(days=7),
        },
    )
    return invitation, raw_token


@transaction.atomic
def accept_invitation(*, user: User, raw_token: str) -> WorkspaceMembership:
    """Redeem a pending token once, preserving any existing membership role."""
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    invitation = (
        WorkspaceInvitation.objects.select_for_update()
        .filter(
            workspace__is_personal=False,
            workspace__archived_at__isnull=True,
            token_hash=token_hash,
            accepted_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    if invitation is None or invitation.email.casefold() != user.email.casefold():
        raise InvalidInvitation
    membership, _ = WorkspaceMembership.objects.get_or_create(
        workspace=invitation.workspace, user=user, defaults={"role": invitation.role}
    )
    invitation.accepted_at = timezone.now()
    invitation.save(update_fields=("accepted_at",))
    return membership


@transaction.atomic
def update_preferences(
    *,
    user: User,
    language: str | None,
    workspace: Workspace | None,
    summary_sources: list[str] | None,
) -> None:
    """Save validated preferences, clearing the override when sources are None."""
    if language is not None:
        user.language = language
        user.save(update_fields=("language",))
    if workspace is None:
        return
    workspace = Workspace.objects.select_for_update().get(pk=workspace.pk)
    if summary_sources is None:
        SummaryPreference.objects.filter(user=user, workspace=workspace).delete()
    else:
        sources = normalize_summary_sources(summary_sources)
        section_ids = classic_section_ids_by_source(workspace)
        pending_sources = unplaced_legacy_sources(workspace)
        if sources:
            requested = set(sources) - {"manual_assets"}
            uses_section_ids = requested <= section_ids.keys() and requested.isdisjoint(
                pending_sources
            )
        else:
            uses_section_ids = not pending_sources
        SummaryPreference.objects.update_or_create(
            user=user,
            workspace=workspace,
            defaults={
                "included_sources": sources,
                "included_section_ids": (
                    [section_id for source in sources for section_id in section_ids.get(source, [])]
                    if uses_section_ids
                    else []
                ),
                "include_manual_assets": "manual_assets" in sources,
                "uses_section_ids": uses_section_ids,
            },
        )
