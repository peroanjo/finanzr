"""Explicit workspace membership and single-record resource sharing."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any, cast
from uuid import UUID, uuid4

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.api.context import active_membership, workspace
from apps.api.request_data import payload
from apps.api.section_projection import section_row, section_rows_queryset
from apps.api.session_projection import user_payload
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.locking import lock_workspaces
from apps.workspaces.models import (
    AssetShare,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    WorkspaceSection,
)
from apps.workspaces.section_compatibility import importer_instrument_kind

RESOURCE_MODELS: dict[str, type[Account] | type[ManualAsset] | type[RealEstateInvestment]] = {
    "account": Account,
    "manual_asset": ManualAsset,
    "real_estate": RealEstateInvestment,
}


def owner(request: Request) -> WorkspaceMembership:
    membership = active_membership(request)
    if membership.role != WorkspaceMembership.Role.OWNER or membership.workspace.is_personal:
        raise PermissionDenied()
    return membership


@api_view(["POST"])
def create_workspace(request: Request) -> Response:
    data = payload(request)
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 120:
        return Response({"error": _("Invalid workspace name")}, status=400)
    with transaction.atomic():
        item = Workspace.objects.create(
            name=name, slug=f"shared-{uuid4().hex}", base_currency=workspace(request).base_currency
        )
        WorkspaceMembership.objects.create(
            workspace=item, user=cast(User, request.user), role="owner"
        )
    request.session["active_workspace_id"] = str(item.pk)
    return Response(user_payload(cast(User, request.user), request), status=201)


@api_view(["GET", "PATCH", "DELETE"])
def workspace_settings(request: Request) -> Response:
    current = workspace(request)
    if request.method == "GET":
        members = current.memberships.select_related("user").order_by("created_at")
        invitations = current.invitations.filter(
            accepted_at__isnull=True, expires_at__gt=timezone.now()
        )
        return Response(
            {
                "id": str(current.pk),
                "name": current.name,
                "is_personal": current.is_personal,
                "role": active_membership(request).role,
                "members": [
                    {
                        "id": str(row.pk),
                        "name": row.user.display_name,
                        "email": row.user.email,
                        "role": row.role,
                        "is_self": row.user_id == request.user.pk,
                    }
                    for row in members
                ],
                "invitations": [
                    {
                        "id": str(row.pk),
                        "email": row.email,
                        "role": row.role,
                        "expires_at": row.expires_at,
                    }
                    for row in invitations
                ]
                if active_membership(request).role == "owner"
                else [],
            }
        )
    owner(request)
    if request.method == "DELETE":
        current.archived_at = timezone.now()
        current.save(update_fields=("archived_at", "updated_at"))
        request.session.pop("active_workspace_id", None)
    else:
        name = str(payload(request).get("name", "")).strip()
        if not name or len(name) > 120:
            return Response({"error": _("Invalid workspace name")}, status=400)
        current.name = name
        current.save(update_fields=("name", "updated_at"))
    return Response(user_payload(cast(User, request.user), request))


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def member_detail(request: Request, member_id: UUID) -> Response:
    current = workspace(request)
    Workspace.objects.select_for_update().get(pk=current.pk)
    item = get_object_or_404(WorkspaceMembership, pk=member_id, workspace=current)
    actor = active_membership(request)
    leaving = request.method == "DELETE" and item.user_id == request.user.pk
    if current.is_personal or (not leaving and actor.role != "owner"):
        raise PermissionDenied()
    role = str(payload(request).get("role", "")) if request.method == "PATCH" else None
    if request.method == "PATCH" and role not in {"owner", "editor", "viewer"}:
        return Response({"error": _("Invalid role")}, status=400)
    if (
        item.role == "owner"
        and role != "owner"
        and current.memberships.filter(role="owner").count() == 1
    ):
        return Response({"error": _("The last owner cannot leave or be demoted")}, status=409)
    if request.method == "DELETE":
        from apps.analytics.models import AnalyticsBoard

        AnalyticsBoard.objects.filter(
            workspace=current,
            created_by=item.user,
            visibility=AnalyticsBoard.Visibility.PRIVATE,
        ).delete()
        item.delete()
    else:
        item.role = cast(str, role)
        item.save(update_fields=("role",))
    return Response(user_payload(cast(User, request.user), request))


@api_view(["DELETE"])
def invitation_detail(request: Request, invitation_id: UUID) -> Response:
    membership = owner(request)
    get_object_or_404(
        WorkspaceInvitation, pk=invitation_id, workspace=membership.workspace
    ).delete()
    return Response(status=204)


def _traded_account_requirements(
    accounts: Iterable[Account],
) -> dict[UUID, tuple[list[str], bool]]:
    traded_by_id = {
        account.pk: account
        for account in accounts
        if account.tracking_mode == Account.TrackingMode.TRADED
    }
    if not traded_by_id:
        return {}
    tx_kinds_by_account: dict[UUID, set[str]] = defaultdict(set)
    for account_id, instrument_kind in (
        Transaction.objects.filter(account_id__in=traded_by_id)
        .values_list("account_id", "instrument__kind")
        .distinct()
    ):
        if instrument_kind:
            tx_kinds_by_account[account_id].add(instrument_kind)
    requirements: dict[UUID, tuple[list[str], bool]] = {}
    for account_id, account in traded_by_id.items():
        kinds = set(tx_kinds_by_account.get(account_id, ()))
        has_unavailable_importer = False
        if account.importer_slug:
            try:
                importer_kind = importer_instrument_kind(account.importer_slug)
            except ModelValidationError:
                has_unavailable_importer = True
            else:
                if importer_kind is not None:
                    kinds.add(importer_kind)
        requirements[account_id] = (sorted(kinds), has_unavailable_importer)
    return requirements


def _account_compatibility_fields(
    account: Account,
    traded_requirements: dict[UUID, tuple[list[str], bool]],
) -> dict[str, Any]:
    required_kinds, has_unavailable_importer = traded_requirements.get(account.pk, ([], False))
    return {
        "tracking_mode": account.tracking_mode,
        "required_instrument_kinds": list(required_kinds),
        "has_unavailable_importer": has_unavailable_importer,
    }


def share_row(
    item: AssetShare,
    *,
    show_target_section: bool,
    traded_requirements: dict[UUID, tuple[list[str], bool]] | None = None,
) -> dict[str, Any]:
    kind = next(key for key in RESOURCE_MODELS if getattr(item, f"{key}_id"))
    resource = getattr(item, kind)
    section = item.target_section if show_target_section else None
    row: dict[str, Any] = {
        "id": str(item.pk),
        "kind": kind,
        "resource_id": str(resource.pk),
        "name": resource.name,
        "target_id": str(item.target_id),
        "target_name": item.target.name,
        "target_section_id": str(section.pk) if section is not None else None,
        "target_section_name": section.name if section is not None else None,
        "access": item.access,
    }
    if kind == "account":
        account = cast(Account, resource)
        reqs = (
            traded_requirements
            if traded_requirements is not None
            else _traded_account_requirements((account,))
        )
        row.update(_account_compatibility_fields(account, reqs))
    return row


def _share_workspaces(user: User) -> tuple[QuerySet[Workspace], QuerySet[Workspace]]:
    owned = Workspace.objects.filter(
        memberships__user=user, memberships__role="owner", archived_at__isnull=True
    )
    targets = Workspace.objects.filter(
        memberships__user=user,
        memberships__role__in=["owner", "editor"],
        archived_at__isnull=True,
        is_personal=False,
    )
    return owned, targets


def _share_target_section(target: Workspace, kind: str, raw: object) -> WorkspaceSection | None:
    if raw is None:
        if kind != "manual_asset" and target.sections.exists():
            raise ValidationError({"target_section_id": _("Select a target section")})
        return None
    if kind == "manual_asset":
        raise ValidationError({"target_section_id": _("Manual assets cannot target a section")})
    try:
        section_id = UUID(str(raw))
    except ValueError as exc:
        raise ValidationError({"target_section_id": _("Invalid section ID")}) from exc
    section = target.sections.filter(pk=section_id, archived_at__isnull=True).first()
    if section is None:
        raise ValidationError(
            {"target_section_id": _("Select an active section in the target workspace")}
        )
    return section


@api_view(["GET", "POST"])
@transaction.atomic
def shares(request: Request) -> Response:
    user = cast(User, request.user)
    owned, targets = _share_workspaces(user)
    if request.method == "GET":
        owned_items_by_kind: dict[str, list[Account | ManualAsset | RealEstateInvestment]] = {}
        native: list[dict[str, str]] = []
        current = workspace(request)
        outgoing_ids: set[UUID] = set()
        for kind, model in RESOURCE_MODELS.items():
            owned_items_by_kind[kind] = list(
                model.objects.filter(workspace__in=owned, archived_at__isnull=True).select_related(
                    "workspace"
                )
            )
            native.extend(
                {
                    "kind": kind,
                    "id": str(item.pk),
                    "name": item.name,
                    "workspace_id": str(current.pk),
                }
                for item in model.objects.filter(workspace=current, archived_at__isnull=True)
            )
            outgoing_ids.update(
                AssetShare.objects.filter(**{f"{kind}__workspace__in": owned}).values_list(
                    "pk", flat=True
                )
            )
        outgoing = list(
            AssetShare.objects.filter(pk__in=outgoing_ids).select_related(
                "target", "target_section", *RESOURCE_MODELS
            )
        )
        incoming = list(
            AssetShare.objects.filter(target=current).select_related(
                "target", "target_section", *RESOURCE_MODELS
            )
        )
        all_accounts: list[Account] = [
            *(cast(Account, item) for item in owned_items_by_kind["account"]),
            *(cast(Account, item.account) for item in outgoing if item.account_id is not None),
            *(cast(Account, item.account) for item in incoming if item.account_id is not None),
        ]
        traded_requirements = _traded_account_requirements(all_accounts)
        resources: list[dict[str, Any]] = []
        for kind, items in owned_items_by_kind.items():
            for item in items:
                entry: dict[str, Any] = {
                    "kind": kind,
                    "id": str(item.pk),
                    "name": item.name,
                    "workspace_id": str(item.workspace_id),
                    "workspace_name": item.workspace.name,
                }
                if kind == "account":
                    entry.update(
                        _account_compatibility_fields(cast(Account, item), traded_requirements)
                    )
                resources.append(entry)
        target_sections: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
        for target_section in section_rows_queryset().filter(workspace__in=targets):
            target_sections[target_section.workspace_id].append(section_row(target_section))
        member_workspace_ids = set(user.memberships.values_list("workspace_id", flat=True))
        return Response(
            {
                "resources": resources,
                "native": native,
                "targets": [
                    {
                        "id": str(item.pk),
                        "name": item.name,
                        "sections": target_sections[item.pk],
                    }
                    for item in targets
                ],
                "outgoing": [
                    share_row(
                        item,
                        show_target_section=item.target_id in member_workspace_ids,
                        traded_requirements=traded_requirements,
                    )
                    for item in outgoing
                ],
                "incoming": [
                    share_row(
                        item,
                        show_target_section=True,
                        traded_requirements=traded_requirements,
                    )
                    for item in incoming
                ],
            }
        )
    data = payload(request)
    kind = str(data.get("kind", ""))
    resource_model = RESOURCE_MODELS.get(kind)
    if resource_model is None or data.get("access") not in ("read", "edit"):
        return Response({"error": _("Invalid share")}, status=400)
    try:
        resource_id, target_id = (
            UUID(str(data.get("resource_id"))),
            UUID(str(data.get("target_id"))),
        )
    except ValueError:
        return Response({"error": _("Invalid resource or workspace")}, status=400)
    item = cast(
        Account | ManualAsset | RealEstateInvestment,
        get_object_or_404(
            resource_model, pk=resource_id, workspace__in=owned, archived_at__isnull=True
        ),
    )
    lock_workspaces(item.workspace_id, target_id)
    target = get_object_or_404(targets, pk=target_id)
    item = cast(
        Account | ManualAsset | RealEstateInvestment,
        get_object_or_404(
            resource_model.objects.select_for_update(no_key=True),
            pk=resource_id,
            workspace__in=owned,
            archived_at__isnull=True,
        ),
    )
    if item.workspace_id == target.pk:
        return Response({"error": _("The resource already belongs to this workspace")}, status=400)
    if item.workspace.base_currency != target.base_currency:
        return Response(
            {"error": _("Shared workspaces must use the same reporting currency")}, status=400
        )
    lookup: dict[str, Any] = {"target": target, kind: item}
    section = _share_target_section(target, kind, data.get("target_section_id"))
    try:
        grant, _created = AssetShare.objects.update_or_create(
            defaults={"access": data["access"], "target_section": section}, **lookup
        )
    except ModelValidationError as exc:
        raise ValidationError({"target_section_id": exc.messages}) from exc
    return Response(share_row(grant, show_target_section=True), status=201)


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def share_detail(request: Request, share_id: UUID) -> Response:
    item = get_object_or_404(AssetShare, pk=share_id)
    kind = next(key for key in RESOURCE_MODELS if getattr(item, f"{key}_id"))
    resource = getattr(item, kind)
    if not WorkspaceMembership.objects.filter(
        user=cast(User, request.user), workspace_id=resource.workspace_id, role="owner"
    ).exists():
        raise PermissionDenied()
    lock_workspaces(resource.workspace_id, item.target_id)
    item = get_object_or_404(AssetShare.objects.select_for_update(), pk=share_id)
    if request.method == "DELETE":
        item.delete()
        return Response(status=204)

    user = cast(User, request.user)
    owned, targets = _share_workspaces(user)
    resource_model = RESOURCE_MODELS[kind]
    resource = cast(
        Account | ManualAsset | RealEstateInvestment,
        get_object_or_404(
            resource_model.objects.select_for_update(no_key=True),
            pk=resource.pk,
            workspace__in=owned,
            archived_at__isnull=True,
        ),
    )
    target = get_object_or_404(targets, pk=item.target_id)
    if resource.workspace.base_currency != target.base_currency:
        raise ValidationError(
            {"error": _("Shared workspaces must use the same reporting currency")}
        )
    data = payload(request)
    updates = []
    if "access" in data:
        if data["access"] not in ("read", "edit"):
            raise ValidationError({"access": _("Invalid share access")})
        item.access = data["access"]
        updates.append("access")
    if "target_section_id" in data:
        item.target_section = _share_target_section(target, kind, data["target_section_id"])
        updates.append("target_section")
    if not updates:
        raise ValidationError({"error": _("Provide a share preference")})
    try:
        item.save(update_fields=updates)
    except ModelValidationError as exc:
        raise ValidationError({"target_section_id": exc.messages}) from exc
    return Response(share_row(item, show_target_section=True))
