"""Shared account projection and workspace-first locks for section APIs."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from django.db.models import QuerySet
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.request import Request

from apps.accounts.models import Account
from apps.api.account_projection import account_responses
from apps.api.account_queries import resolve_provider
from apps.api.context import active_membership
from apps.api.projection import provider_name
from apps.api.sharing import require_resource_write
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.users.models import User
from apps.workspaces.locking import lock_workspaces
from apps.workspaces.models import AssetShare, WorkspaceMembership, WorkspaceSection


class SectionWriteConflict(APIException):
    status_code = 409
    default_code = "section_write_conflict"


def lock_section_for_write(section: WorkspaceSection, *owner_ids: UUID) -> WorkspaceSection:
    # Section lifecycle and share placement acquire workspace locks before resource locks.
    lock_workspaces(section.workspace_id, *owner_ids)
    section = get_object_or_404(WorkspaceSection.objects.select_related("workspace"), pk=section.pk)
    if section.archived_at is not None:
        raise SectionWriteConflict(_("The section is archived"))
    return section


def lock_section_accounts_for_write(
    request: Request,
    section: WorkspaceSection,
    queryset: Callable[[WorkspaceSection], QuerySet[Account]],
    *account_ids: UUID,
    delete_resource: bool = False,
) -> tuple[WorkspaceSection, dict[UUID, Account]]:
    # Resolve placements again after locking, in case a share or account moved.
    ids = set(account_ids)
    owners = dict(queryset(section).filter(pk__in=ids).values_list("pk", "workspace_id"))
    section = lock_section_for_write(section, *owners.values())
    locked = {
        item.pk: item
        for item in queryset(section)
        .filter(pk__in=owners)
        .select_related("workspace", "provider", "section")
        .order_by("pk")
        .select_for_update(of=("self",))
        if item.workspace_id == owners[item.pk]
    }
    if locked.keys() != ids:
        raise Http404
    for item in locked.values():
        require_resource_write(request, item, delete_resource=delete_resource)
        if item.section and item.section.archived_at is not None:
            raise SectionWriteConflict(_("The account's owning section is archived"))
    return section, locked


def section_account_rows(
    request: Request,
    section: WorkspaceSection,
    accounts: list[Account],
    extra_fields: Callable[[Account], dict[str, Any]],
) -> list[dict[str, Any]]:
    actor = active_membership(request)
    writable = (
        actor.role != WorkspaceMembership.Role.VIEWER
        and actor.user.role != User.Role.DEMO
        and section.archived_at is None
    )
    shared_ids = [item.pk for item in accounts if item.workspace_id != section.workspace_id]
    editable_shares = (
        set(
            AssetShare.objects.filter(
                target_section=section, account_id__in=shared_ids, access=AssetShare.Access.EDIT
            ).values_list("account_id", flat=True)
        )
        if writable and shared_ids
        else set()
    )

    def project(item: Account) -> dict[str, Any]:
        shared = item.workspace_id != section.workspace_id
        owner_active = item.section is None or item.section.archived_at is None
        return {
            "id": str(item.pk),
            "section_id": str(section.pk),
            "name": item.name,
            "platform": provider_name(item),
            "subtype": item.subtype,
            "currency": item.currency,
            "tracking_mode": item.tracking_mode,
            "is_shared": shared,
            "can_edit": writable and owner_active and (not shared or item.pk in editable_shares),
            "can_delete": writable and owner_active and not shared,
            **extra_fields(item),
        }

    return account_responses(accounts, project)


def update_account_metadata(item: Account, data: dict[str, Any]) -> list[str]:
    fields: list[str] = []
    for field in ("name", "subtype"):
        if field in data:
            setattr(item, field, data[field])
            fields.append(field)
    if "platform" in data:
        item.provider, item.provider_label = resolve_provider(data["platform"])
        fields.extend(("provider", "provider_label"))
    if "currency" in data:
        try:
            item.currency = normalize_currency(data["currency"])
        except CurrencyConversionError as exc:
            raise ValidationError({"error": _("The currency code is invalid")}) from exc
        fields.append("currency")
    return fields
