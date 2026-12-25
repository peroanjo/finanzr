from __future__ import annotations

from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.api.account_queries import find_traded_account
from apps.api.instrument_queries import workspace_instrument
from apps.api.permissions import forbidden_if_readonly
from apps.api.request_data import payload
from apps.api.schemas.transactions import (
    CryptoTransactionRequestSerializer,
    FundTransactionRequestSerializer,
    StockTransactionRequestSerializer,
)
from apps.api.sharing import require_resource_write, visible_accounts
from apps.api.transaction_projection import transaction_row
from apps.api.transaction_queries import selected_traded_account, transaction_rows
from apps.market_data.models import Instrument, InstrumentIdentifier
from apps.transactions import services
from apps.transactions.models import Transaction


def transaction_list(request: Request, kind: str) -> Response:
    try:
        selected_account = selected_traded_account(request, kind)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)
    return Response(transaction_rows(request, kind, selected_account))


def save_manual_transaction(
    request: Request,
    kind: str,
    item: Transaction | None = None,
) -> Response:
    if item is not None:
        require_resource_write(request, item.account)
    raw_data = payload(request)
    if "cuenta_id" in raw_data or "cuenta_id_original" in raw_data:
        return Response({"error": _("Use account_id for account selection")}, status=400)
    data = dict(raw_data)
    for optional_field in ("settlement_date", "fx_rate_to_base", "fx_rate_date"):
        if data.get(optional_field) == "":
            data[optional_field] = None
    serializer_class = {
        Instrument.Kind.FUND: FundTransactionRequestSerializer,
        Instrument.Kind.STOCK: StockTransactionRequestSerializer,
        Instrument.Kind.CRYPTO: CryptoTransactionRequestSerializer,
    }[Instrument.Kind(kind)]
    serializer = serializer_class(data=data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    data = serializer.validated_data
    account_kind = {
        Instrument.Kind.FUND: Account.Kind.FUNDS,
        Instrument.Kind.STOCK: Account.Kind.STOCKS,
        Instrument.Kind.CRYPTO: Account.Kind.CRYPTO,
    }[Instrument.Kind(kind)]
    scheme = (
        InstrumentIdentifier.Scheme.CRYPTO_SYMBOL
        if kind == Instrument.Kind.CRYPTO
        else InstrumentIdentifier.Scheme.ISIN
    )
    asset_key = "symbol" if kind == Instrument.Kind.CRYPTO else "isin"
    try:
        services.manual_operation(kind, data["operation_type"])
        account = find_traded_account(request, account_kind, data["account_id"], require_write=True)
        services.validate_transaction_move(item, account)
        instrument = workspace_instrument(request, scheme, data[asset_key])
        saved = services.save_manual_transaction(
            kind=kind, account=account, instrument=instrument, data=data, item=item
        )
    except services.ManualTransactionError as exc:
        return Response({"error": exc.public_message}, status=400)
    return Response(transaction_row(saved), status=201 if item is None else 200)


def transaction_collection(request: Request, kind: str) -> Response:
    if request.method == "GET":
        return transaction_list(request, kind)
    if denied := forbidden_if_readonly(request):
        return denied
    return save_manual_transaction(request, kind)


@api_view(["GET", "POST"])
def orders(request: Request) -> Response:
    return transaction_collection(request, Instrument.Kind.FUND)


@api_view(["GET", "POST"])
def stock_orders(request: Request) -> Response:
    return transaction_collection(request, Instrument.Kind.STOCK)


@api_view(["GET", "POST"])
def crypto_orders(request: Request) -> Response:
    return transaction_collection(request, Instrument.Kind.CRYPTO)


def transaction_detail(request: Request, kind: str, transaction_id: UUID) -> Response:
    """Edit or remove one transaction by UUID within the active workspace."""
    if denied := forbidden_if_readonly(request):
        return denied
    if request.method == "PUT":
        data = payload(request)
        if "cuenta_id" in data or "cuenta_id_original" in data:
            return Response({"error": _("Use account_id for account selection")}, status=400)
        queryset = Transaction.objects.filter(
            account__in=visible_accounts(request),
            instrument__kind=kind,
            pk=transaction_id,
        )
        item = get_object_or_404(queryset.select_related("instrument"))
        return save_manual_transaction(request, item.instrument.kind, item)
    if "cuenta_id" in request.query_params:
        return Response({"error": _("Use account_id for account selection")}, status=400)
    item = get_object_or_404(
        Transaction.objects.filter(
            account__in=visible_accounts(request),
            instrument__kind=kind,
            pk=transaction_id,
        )
    )
    require_resource_write(request, item.account)
    item.delete()
    return Response({"ok": True})


@api_view(["PUT", "DELETE"])
def fund_transaction_detail(request: Request, transaction_id: UUID) -> Response:
    return transaction_detail(request, Instrument.Kind.FUND, transaction_id)


@api_view(["PUT", "DELETE"])
def stock_transaction_detail(request: Request, transaction_id: UUID) -> Response:
    return transaction_detail(request, Instrument.Kind.STOCK, transaction_id)


@api_view(["PUT", "DELETE"])
def crypto_transaction_detail(request: Request, transaction_id: UUID) -> Response:
    return transaction_detail(request, Instrument.Kind.CRYPTO, transaction_id)
