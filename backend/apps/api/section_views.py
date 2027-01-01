"""Workspace section management endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import cast
from uuid import UUID

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.api.context import active_membership
from apps.api.schemas import sections as schemas
from apps.api.section_projection import section_catalog, section_row, section_rows_queryset
from apps.common.i18n import effective_language
from apps.real_estate.models import RealEstateInvestment
from apps.users.models import User
from apps.workspaces import section_services
from apps.workspaces.models import WorkspaceMembership


class SectionOccupied(APIException):
    status_code = 409
    default_code = "section_occupied"


@contextmanager
def _section_mutation() -> Iterator[None]:
    try:
        with transaction.atomic():
            yield
    except section_services.SectionPermissionDenied as exc:
        raise PermissionDenied() from exc
    except section_services.SectionNotEmptyError as exc:
        raise SectionOccupied(_("The section still contains resources")) from exc
    except section_services.SectionArchivedError as exc:
        raise ValidationError({"error": _("The section is archived")}) from exc
    except section_services.SectionIncompatibleError as exc:
        raise ValidationError({"error": _(str(exc))}) from exc
    except ModelValidationError as exc:
        raise ValidationError({"error": exc.messages[0]}) from exc


def _require_owner(actor: WorkspaceMembership) -> None:
    if actor.role != WorkspaceMembership.Role.OWNER:
        raise PermissionDenied()


@api_view(["GET", "POST"])
def sections(request: Request) -> Response:
    actor = active_membership(request)
    if request.method == "GET":
        rows = section_rows_queryset(
            actor.workspace, include_archived=request.query_params.get("include_archived") == "1"
        )
        return Response([section_row(section) for section in rows])
    _require_owner(actor)
    serializer = schemas.SectionCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with _section_mutation():
        item = section_services.create_section(
            actor, language=effective_language(actor.user, request), **serializer.validated_data
        )
        row = section_row(section_rows_queryset(actor.workspace).get(pk=item.pk))
    return Response(row, status=201)


@api_view(["GET", "PATCH", "DELETE"])
def section_detail(request: Request, section_id: UUID) -> Response:
    actor = active_membership(request)
    rows = section_rows_queryset(actor.workspace, include_archived=True)
    item = get_object_or_404(rows, pk=section_id)
    if request.method == "GET":
        return Response(section_row(item))
    _require_owner(actor)
    with _section_mutation():
        if request.method == "DELETE":
            section_services.delete_section(actor, item)
            return Response(status=204)
        serializer = schemas.SectionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        archived = changes.pop("archived", None)
        section = section_services.update_section(actor, item, **changes) if changes else item
        if archived is not None:
            set_archived = (
                section_services.archive_section if archived else section_services.unarchive_section
            )
            set_archived(actor, section)
        return Response(section_row(rows.get(pk=section_id)))


@api_view(["POST"])
def section_reorder(request: Request) -> Response:
    actor = active_membership(request)
    _require_owner(actor)
    serializer = schemas.SectionReorderSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with _section_mutation():
        section_services.reorder_sections(actor, serializer.validated_data["section_ids"])
        return Response(
            [section_row(section) for section in section_rows_queryset(actor.workspace)]
        )


@api_view(["POST"])
def section_apply_starter_kit(request: Request) -> Response:
    actor = active_membership(request)
    _require_owner(actor)
    serializer = schemas.SectionStarterKitSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with _section_mutation():
        created = section_services.apply_starter_kit(
            actor,
            serializer.validated_data["starter_kit"],
            language=effective_language(actor.user, request),
        )
        rows = section_rows_queryset(actor.workspace).filter(pk__in=[item.pk for item in created])
        return Response([section_row(section) for section in rows], status=201)


@api_view(["POST"])
def section_move_resource(request: Request, section_id: UUID) -> Response:
    actor = active_membership(request)
    _require_owner(actor)
    item = get_object_or_404(actor.workspace.sections.all(), pk=section_id)
    serializer = schemas.SectionMoveSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    kind = serializer.validated_data["kind"]
    resource_id = serializer.validated_data["resource_id"]
    with _section_mutation():
        if kind == "account":
            account = get_object_or_404(Account, pk=resource_id, workspace=actor.workspace)
            section_services.move_account_to_section(actor, account, item)
        else:
            project = get_object_or_404(
                RealEstateInvestment, pk=resource_id, workspace=actor.workspace
            )
            section_services.move_real_estate_to_section(actor, project, item)
        return Response(section_row(section_rows_queryset(actor.workspace).get(pk=section_id)))


@api_view(["GET"])
def section_templates(request: Request) -> Response:
    return Response(section_catalog(effective_language(cast(User, request.user), request)))
