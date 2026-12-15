import hashlib
from datetime import timedelta
from unittest.mock import patch

import pytest
from apps.common.models import SummaryPreference
from apps.users.models import User
from apps.workspaces import services
from apps.workspaces.models import Workspace, WorkspaceInvitation, WorkspaceMembership
from django.db import IntegrityError
from django.utils import timezone

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner() -> WorkspaceMembership:
    workspace = Workspace.objects.create(name="Synthetic workspace", slug="synthetic-workspace")
    user = User.objects.create_user(email="owner@example.com")
    return WorkspaceMembership.objects.create(
        workspace=workspace, user=user, role=WorkspaceMembership.Role.OWNER
    )


@pytest.fixture
def recipient() -> User:
    return User.objects.create_user(email="recipient@example.com")


def test_create_invitation_rejects_personal_workspace(owner: WorkspaceMembership) -> None:
    owner.workspace.is_personal = True
    owner.workspace.save(update_fields=("is_personal",))
    with pytest.raises(services.InvitationPermissionDenied):
        services.create_invitation(actor=owner, email="recipient@example.com", role="editor")
    assert not WorkspaceInvitation.objects.exists()


def test_create_invitation_rejects_non_owner(owner: WorkspaceMembership) -> None:
    owner.role = WorkspaceMembership.Role.EDITOR
    owner.save(update_fields=("role",))
    with pytest.raises(services.InvitationPermissionDenied):
        services.create_invitation(actor=owner, email="recipient@example.com", role="editor")
    assert not WorkspaceInvitation.objects.exists()


@pytest.mark.parametrize("role", ["owner", "unknown"])
def test_create_invitation_validates_role(owner: WorkspaceMembership, role: str) -> None:
    with pytest.raises(services.InvalidInvitationRole):
        services.create_invitation(actor=owner, email="recipient@example.com", role=role)
    assert not WorkspaceInvitation.objects.exists()


def test_create_invitation_stores_hash_and_seven_day_expiry(owner: WorkspaceMembership) -> None:
    now = timezone.now()
    with patch("apps.workspaces.services.timezone.now", return_value=now):
        invitation, token = services.create_invitation(
            actor=owner, email=" Recipient@Example.com ", role="editor"
        )
    invitation.refresh_from_db()
    assert invitation.email == "recipient@example.com"
    assert invitation.role == WorkspaceMembership.Role.EDITOR
    assert invitation.invited_by_id == owner.user_id
    assert invitation.token_hash != token
    assert invitation.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert invitation.expires_at == now + timedelta(days=7)


def test_resending_invitation_replaces_the_pending_token(
    owner: WorkspaceMembership, recipient: User
) -> None:
    invitation, old_token = services.create_invitation(
        actor=owner, email=recipient.email, role="editor"
    )
    resent, new_token = services.create_invitation(
        actor=owner, email=recipient.email, role="viewer"
    )
    assert resent.pk == invitation.pk
    assert WorkspaceInvitation.objects.count() == 1
    with pytest.raises(services.InvalidInvitation):
        services.accept_invitation(user=recipient, raw_token=old_token)
    assert services.accept_invitation(user=recipient, raw_token=new_token).role == "viewer"


def test_accept_invitation_creates_membership_and_rejects_replay(
    owner: WorkspaceMembership, recipient: User
) -> None:
    invitation, token = services.create_invitation(
        actor=owner, email=recipient.email, role="editor"
    )
    membership = services.accept_invitation(user=recipient, raw_token=token)
    assert membership == WorkspaceMembership.objects.get(workspace=owner.workspace, user=recipient)
    assert membership.role == WorkspaceMembership.Role.EDITOR
    invitation.refresh_from_db()
    assert invitation.accepted_at is not None
    with pytest.raises(services.InvalidInvitation):
        services.accept_invitation(user=recipient, raw_token=token)


def test_accept_invitation_rejects_expired_token(
    owner: WorkspaceMembership, recipient: User
) -> None:
    invitation, token = services.create_invitation(
        actor=owner, email=recipient.email, role="editor"
    )
    with (
        patch("apps.workspaces.services.timezone.now", return_value=invitation.expires_at),
        pytest.raises(services.InvalidInvitation),
    ):
        services.accept_invitation(user=recipient, raw_token=token)
    invitation.refresh_from_db()
    assert invitation.accepted_at is None
    assert not WorkspaceMembership.objects.filter(
        workspace=owner.workspace, user=recipient
    ).exists()


def test_accept_invitation_retains_existing_member_role(
    owner: WorkspaceMembership, recipient: User
) -> None:
    invitation, token = services.create_invitation(
        actor=owner, email=recipient.email, role="viewer"
    )
    existing = WorkspaceMembership.objects.create(
        workspace=owner.workspace, user=recipient, role=WorkspaceMembership.Role.OWNER
    )
    assert services.accept_invitation(user=recipient, raw_token=token) == existing
    existing.refresh_from_db()
    invitation.refresh_from_db()
    assert existing.role == WorkspaceMembership.Role.OWNER
    assert invitation.accepted_at is not None


def test_update_preferences_saves_language_and_workspace_sources(
    owner: WorkspaceMembership,
) -> None:
    user, workspace = owner.user, owner.workspace
    services.update_preferences(
        user=user, language="en", workspace=workspace, summary_sources=["stocks"]
    )
    user.refresh_from_db()
    assert user.language == "en"
    assert SummaryPreference.objects.get(user=user, workspace=workspace).included_sources == [
        "stocks"
    ]

    services.update_preferences(user=user, language=None, workspace=workspace, summary_sources=None)
    user.refresh_from_db()
    assert user.language == "en"
    assert not SummaryPreference.objects.filter(user=user, workspace=workspace).exists()


def test_update_preferences_rolls_back_language_when_workspace_write_fails(
    owner: WorkspaceMembership,
) -> None:
    user, workspace = owner.user, owner.workspace
    original_language = user.language
    with (
        patch.object(SummaryPreference.objects, "update_or_create", side_effect=IntegrityError),
        pytest.raises(IntegrityError),
    ):
        services.update_preferences(
            user=user, language="en", workspace=workspace, summary_sources=["stocks"]
        )
    user.refresh_from_db()
    assert user.language == original_language
    assert not SummaryPreference.objects.filter(user=user, workspace=workspace).exists()
