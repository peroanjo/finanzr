from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from django.http import Http404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.api.account_queries import kind_accounts
from apps.api.context import workspace
from apps.api.permissions import forbidden_if_readonly
from apps.api.schemas.imports import UploadRequestSerializer
from apps.api.section_account_access import SectionWriteConflict
from apps.api.sharing import require_resource_write
from apps.imports.services import (
    FileImportResult,
    ImportServiceError,
    import_prepared_file,
    prepare_import,
)
from apps.users.models import User
from apps.workspaces.models import AssetShare, WorkspaceSection
from finanzr.importers import importers


def _upload_response(result: FileImportResult) -> Response:
    payload: dict[str, object] = {
        "imported": result.imported,
        "skipped": result.skipped,
        "total": result.total,
    }
    if result.duplicate:
        payload["duplicate"] = True
    elif result.skipped_pairs is not None:
        payload["pares_ignorados"] = result.skipped_pairs
    return Response(payload)


def upload(
    request: Request,
    slug: str,
    account_kind: str,
    instrument_kind: str,
    *,
    account: Account,
    section: WorkspaceSection,
) -> Response:
    if denied := forbidden_if_readonly(request):
        return denied
    uploaded = request.FILES.get("file")
    request_data = request.data if isinstance(request.data, Mapping) else {}
    if "cuenta_id" in request_data:
        return Response({"error": _("Use account_id for account selection")}, status=400)
    if not uploaded:
        return Response({"error": _("A file and an account are required")}, status=400)
    serializer = UploadRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    data = serializer.validated_data
    uploaded = data["file"]
    current = workspace(request)

    def authorize(locked: Account) -> WorkspaceSection | None:
        if not kind_accounts(request, account_kind).filter(pk=locked.pk).exists():
            raise Http404
        require_resource_write(request, locked)
        owning = locked.section
        target = owning
        if locked.workspace_id != current.pk:
            grant = AssetShare.objects.select_related("target_section").get(
                account=locked, target=current
            )
            target = grant.target_section
        if target is None or target.pk != section.pk:
            raise Http404
        if locked.importer_slug != slug:
            raise ValidationError(
                {"error": _("The active importer is not compatible with the account")}
            )
        for placement in (target, owning):
            if placement is None:
                continue
            if placement.archived_at is not None:
                raise SectionWriteConflict(_("The section is archived"))
            if instrument_kind not in placement.config.get("allowed_instrument_kinds", ()):
                raise ValidationError(
                    {"error": _("The account importer is incompatible with the section")}
                )
        return target

    try:
        source = prepare_import(
            filename=uploaded.name, read_content=uploaded.read, importer_slug=slug
        )
        result = import_prepared_file(
            source,
            account=account,
            actor=cast(User, request.user),
            can_write_catalog=account.workspace_id == current.pk,
            instrument_kind=instrument_kind,
            current_workspace_id=current.pk,
            authorize=authorize,
        )
    except ImportServiceError as exc:
        return Response({"error": exc.public_message}, status=400)
    return _upload_response(result)


@api_view(["GET"])
def catalog(request: Request) -> Response:
    return Response(importers.catalog())
