from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.context import workspace
from apps.api.instrument_queries import instrument_rows
from apps.api.market_data_projection import (
    instrument_row,
)
from apps.api.permissions import forbidden_if_readonly
from apps.api.request_data import payload
from apps.api.schemas.instruments import (
    InstrumentRequestSerializer,
    InstrumentUpdateRequestSerializer,
)
from apps.market_data import services
from apps.market_data.fx import CurrencyConversionError
from apps.market_data.identifier_validation import InstrumentIdentifierError
from apps.market_data.models import Instrument


def instruments(request: Request, kind: str) -> Response:
    return Response(instrument_rows(request, kind))


@api_view(["GET"])
def funds(request: Request) -> Response:
    return instruments(request, Instrument.Kind.FUND)


def _instrument_request_serializer(kind: str, data: dict[str, Any], *, update: bool) -> Any:
    """Validate a native instrument body and contextualize identifier schemes."""
    return (InstrumentUpdateRequestSerializer if update else InstrumentRequestSerializer)(
        data=data, context={"instrument_kind": kind}
    )


def create_instrument(request: Request, kind: str) -> Response:
    if denied := forbidden_if_readonly(request):
        return denied
    serializer = _instrument_request_serializer(kind, payload(request), update=False)
    if not serializer.is_valid():
        return Response(serializer.errors, status=400)
    data = cast(dict[str, Any], serializer.validated_data)
    try:
        item = services.create_instrument(workspace(request), kind, data)
    except services.SharedCatalogConflict as exc:
        return Response({"error": exc.public_message}, status=409)
    except InstrumentIdentifierError as exc:
        return Response(serializers.ValidationError(exc.detail).detail, status=400)
    except (services.CatalogWriteError, CurrencyConversionError) as exc:
        return Response({"error": exc.public_message}, status=400)
    return Response(instrument_row(item), status=201)


@api_view(["GET", "POST"])
def stocks(request: Request) -> Response:
    if request.method == "POST":
        return create_instrument(request, Instrument.Kind.STOCK)
    return instruments(request, Instrument.Kind.STOCK)


@api_view(["GET", "POST"])
def cryptos(request: Request) -> Response:
    if request.method == "POST":
        return create_instrument(request, Instrument.Kind.CRYPTO)
    return instruments(request, Instrument.Kind.CRYPTO)


def update_instrument(request: Request, instrument_id: UUID, kind: str) -> Response:
    if denied := forbidden_if_readonly(request):
        return denied
    current_workspace = workspace(request)
    visible_id = (
        Instrument.objects.filter(pk=instrument_id, kind=kind)
        .filter(
            Q(workspace_links__workspace=current_workspace)
            | Q(transactions__account__workspace=current_workspace)
        )
        .values_list("pk", flat=True)
        .first()
    )
    if visible_id is None:
        raise Http404
    item = get_object_or_404(Instrument.objects.get_queryset(), pk=visible_id, kind=kind)
    serializer = _instrument_request_serializer(kind, payload(request), update=True)
    if not serializer.is_valid():
        return Response(serializer.errors, status=400)
    data = cast(dict[str, Any], serializer.validated_data)
    try:
        item = services.update_instrument(current_workspace, item, data)
    except services.SharedCatalogConflict as exc:
        return Response({"error": exc.public_message}, status=409)
    except InstrumentIdentifierError as exc:
        return Response(serializers.ValidationError(exc.detail).detail, status=400)
    except (services.CatalogWriteError, CurrencyConversionError) as exc:
        return Response({"error": exc.public_message}, status=400)
    return Response(instrument_row(item))


@api_view(["PUT"])
def fund_detail(request: Request, instrument_id: UUID) -> Response:
    return update_instrument(request, instrument_id, Instrument.Kind.FUND)


@api_view(["PUT"])
def stock_detail(request: Request, instrument_id: UUID) -> Response:
    return update_instrument(request, instrument_id, Instrument.Kind.STOCK)


@api_view(["PUT"])
def crypto_detail(request: Request, instrument_id: UUID) -> Response:
    return update_instrument(request, instrument_id, Instrument.Kind.CRYPTO)
