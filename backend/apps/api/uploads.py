from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from django.http import Http404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.api.account_queries import find_traded_account, kind_accounts
from apps.api.context import workspace
from apps.api.permissions import forbidden_if_readonly
from apps.api.schemas.imports import AccountUploadRequestSerializer, UploadRequestSerializer
from apps.api.sharing import require_resource_write
from apps.imports.services import (
    FileImportResult,
    ImportServiceError,
    import_prepared_file,
    prepare_import,
)
from apps.market_data.models import Instrument
from apps.users.models import User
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
    account: Account | None = None,
) -> Response:
    if denied := forbidden_if_readonly(request):
        return denied
    uploaded = request.FILES.get("file")
    request_data = request.data if isinstance(request.data, Mapping) else {}
    if "cuenta_id" in request_data:
        return Response({"error": _("Use account_id for account selection")}, status=400)
    if not uploaded or (account is None and not request_data.get("account_id")):
        return Response({"error": _("A file and an account are required")}, status=400)
    serializer_class = (
        UploadRequestSerializer if account is not None else AccountUploadRequestSerializer
    )
    serializer = serializer_class(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    data = serializer.validated_data
    uploaded = data["file"]
    try:
        # Generic uploads validate the file before resolving the selected account.
        source = prepare_import(
            filename=uploaded.name, read_content=uploaded.read, importer_slug=slug
        )
        if account is None:
            account = find_traded_account(request, account_kind, data["account_id"])
        else:
            if not kind_accounts(request, account_kind).filter(pk=account.pk).exists():
                raise Http404
            require_resource_write(request, account)
        result = import_prepared_file(
            source,
            account=account,
            actor=cast(User, request.user),
            can_write_catalog=account.workspace_id == workspace(request).pk,
            instrument_kind=instrument_kind,
        )
    except ImportServiceError as exc:
        return Response({"error": exc.public_message}, status=400)
    return _upload_response(result)


@api_view(["GET"])
def catalog(request: Request) -> Response:
    return Response(importers.catalog())


@api_view(["POST"])
def upload_funds(request: Request) -> Response:
    return upload(request, "fund_broker", Account.Kind.FUNDS, Instrument.Kind.FUND)


@api_view(["POST"])
def upload_trade_republic(request: Request) -> Response:
    return upload(request, "trade_republic", Account.Kind.STOCKS, Instrument.Kind.STOCK)


@api_view(["POST"])
def upload_kraken_pro(request: Request) -> Response:
    # The stable importer slug is kept for existing import batches. Its input
    # contract has only been validated against KrakenPro's Spot Trades export.
    return upload(request, "kraken_spot", Account.Kind.CRYPTO, Instrument.Kind.CRYPTO)


ACCOUNT_IMPORT_CONFIG = {
    Account.Kind.FUNDS: ("fund_orders", Instrument.Kind.FUND),
    Account.Kind.STOCKS: ("stock_orders", Instrument.Kind.STOCK),
    Account.Kind.CRYPTO: ("crypto_orders", Instrument.Kind.CRYPTO),
}


@api_view(["POST"])
def upload_for_account(request: Request, kind: str, account_id: UUID) -> Response:
    try:
        account_kind = Account.Kind(kind)
    except ValueError:
        return Response({"error": _("This account type does not support importers")}, status=400)
    config = ACCOUNT_IMPORT_CONFIG.get(account_kind)
    if not config:
        return Response({"error": _("This account type does not support importers")}, status=400)
    account = find_traded_account(request, account_kind, account_id)
    if not account.importer_slug:
        return Response({"error": _("The account does not have an active importer")}, status=400)
    expected_target, instrument_kind = config
    try:
        importer = importers.get(account.importer_slug)
    except KeyError:
        return Response({"error": _("The active importer is no longer available")}, status=400)
    if importer.target != expected_target:
        return Response(
            {"error": _("The active importer is not compatible with the account")}, status=400
        )

    return upload(
        request,
        account.importer_slug,
        account_kind,
        instrument_kind,
        account=account,
    )
