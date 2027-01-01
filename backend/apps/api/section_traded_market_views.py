"""Market quotes, charts, and corporate actions for traded sections."""

from typing import cast
from uuid import UUID

from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.market_queries import price_rows_in_scopes
from apps.api.market_views import _stock_split_row, fetch_instrument_prices, instrument_chart
from apps.api.permissions import forbidden_if_readonly
from apps.api.schemas.market import StockSplitRequestSerializer
from apps.api.schemas.sections import SectionPriceRequestSerializer
from apps.api.section_account_access import lock_section_for_write
from apps.api.section_traded_queries import section_instruments, traded_accounts
from apps.api.section_traded_views import lock_traded_catalog_section, traded_section
from apps.api.sharing import (
    market_scope_for_workspace,
    market_scopes_for_workspace,
    scoped_market_rows,
)
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import Instrument, StockSplit, WorkspaceMarketPriceOverride
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceSection


def _market_scope(
    section: WorkspaceSection, instrument_id: UUID, *, write: bool = False
) -> Workspace:
    return market_scope_for_workspace(
        section.workspace, instrument_id, write=write, accounts=traded_accounts(section)
    )


def _prices(section: WorkspaceSection) -> Response:
    instruments = section_instruments(section).order_by().values_list("pk", flat=True)
    scopes = market_scopes_for_workspace(
        section.workspace, instruments, accounts=traded_accounts(section)
    )
    try:
        return Response(price_rows_in_scopes(section.workspace, scopes))
    except CurrencyConversionError as exc:
        return Response({"error": exc.public_message}, status=502)


@api_view(["GET", "POST"])
@transaction.atomic
def section_traded_prices(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    if request.method != "POST":
        return _prices(section)

    serializer = SectionPriceRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    section = lock_traded_catalog_section(section, data["instrument_id"])
    if denied := forbidden_if_readonly(request):
        return denied
    instrument = get_object_or_404(section_instruments(section), pk=data["instrument_id"])
    scope = _market_scope(section, instrument.pk, write=True)
    try:
        currency = normalize_currency(data.get("currency") or instrument.quote_currency)
    except CurrencyConversionError as exc:
        raise ValidationError({"error": exc.public_message}) from exc
    if data["close"] < 0:
        raise ValidationError({"error": _("The price cannot be negative")})
    WorkspaceMarketPriceOverride.objects.update_or_create(
        workspace=scope,
        instrument=instrument,
        defaults={
            "quoted_at": timezone.now(),
            "close": data["close"],
            "currency": currency,
            "source": "manual",
        },
    )
    return Response({"ok": True})


@api_view(["DELETE"])
@transaction.atomic
def section_traded_price(request: Request, section_id: UUID, instrument_id: UUID) -> Response:
    section = lock_traded_catalog_section(traded_section(request, section_id), instrument_id)
    if denied := forbidden_if_readonly(request):
        return denied
    instrument = get_object_or_404(section_instruments(section), pk=instrument_id)
    scope = _market_scope(section, instrument.pk, write=True)
    WorkspaceMarketPriceOverride.objects.filter(workspace=scope, instrument=instrument).delete()
    return Response({"ok": True})


@api_view(["POST"])
def section_traded_fetch_prices(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    if denied := forbidden_if_readonly(request):
        return denied
    ids = list(section_instruments(section).order_by("pk").values_list("pk", flat=True))
    results = []
    for pk in ids:
        # Each quote is independent. Release its catalog locks before fetching
        # the next quote so concurrent uploads can lock assets in file order.
        with transaction.atomic():
            section = lock_traded_catalog_section(section, pk)
            instrument = section_instruments(section).filter(pk=pk).first()
            if instrument is None:
                continue
            scope = _market_scope(section, pk)
            response = fetch_instrument_prices(request, [instrument], scopes={pk: scope})
            results.extend(response.data["results"])
    return Response({"results": results})


def _split_instruments(section: WorkspaceSection, *, write: bool = False) -> QuerySet[Instrument]:
    supported = {Instrument.Kind.STOCK, Instrument.Kind.ETF}
    if supported.isdisjoint(section.config["allowed_instrument_kinds"]):
        raise ValidationError({"error": _("Stock splits are disabled for this section")})
    if write and not section.config.get("enable_splits", True):
        raise ValidationError({"error": _("Stock splits are disabled for this section")})
    return section_instruments(section).filter(kind__in=supported)


def _splits(section: WorkspaceSection, instrument_ids: list[UUID]) -> QuerySet[StockSplit]:
    scopes = market_scopes_for_workspace(
        section.workspace, instrument_ids, accounts=traded_accounts(section)
    )
    return scoped_market_rows(StockSplit, scopes)


@api_view(["GET", "POST"])
@transaction.atomic
def section_traded_splits(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    if request.method != "POST":
        ids = list(_split_instruments(section, write=False).values_list("pk", flat=True))
        return Response([_stock_split_row(item) for item in _splits(section, ids)])

    serializer = StockSplitRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    section = lock_traded_catalog_section(section, data["instrument_id"])
    if denied := forbidden_if_readonly(request):
        return denied
    instrument = get_object_or_404(
        _split_instruments(section, write=True), pk=data["instrument_id"]
    )
    scope = _market_scope(section, instrument.pk, write=True)
    # Share the row lock with legacy split writes for this instrument.
    locked = Instrument.objects.select_for_update(of=("self",)).get(pk=instrument.pk)
    item, _created = StockSplit.objects.update_or_create(
        workspace=scope,
        instrument=locked,
        effective_date=data["effective_date"],
        defaults={
            "ratio": data["ratio"],
            "source": data["source"],
            "confirmed_by": cast(User, request.user),
        },
    )
    return Response(_stock_split_row(item))


@api_view(["DELETE"])
@transaction.atomic
def section_traded_split(request: Request, section_id: UUID, split_id: UUID) -> Response:
    section = traded_section(request, section_id)
    lookup = StockSplit.objects.filter(
        pk=split_id, instrument__in=_split_instruments(section, write=True)
    )
    instrument_id = lookup.values_list("instrument_id", flat=True).first()
    if instrument_id is None:
        lock_section_for_write(section)
        raise Http404

    section = lock_traded_catalog_section(section, instrument_id)
    if denied := forbidden_if_readonly(request):
        return denied
    instrument = get_object_or_404(_split_instruments(section, write=True), pk=instrument_id)
    scope = _market_scope(section, instrument.pk, write=True)
    item = get_object_or_404(StockSplit, pk=split_id, workspace=scope, instrument=instrument)
    item.delete()
    return Response({"ok": True})


@api_view(["GET"])
def section_traded_chart(request: Request, section_id: UUID, instrument_id: UUID) -> Response:
    section = traded_section(request, section_id)
    instrument = get_object_or_404(section_instruments(section), pk=instrument_id)
    return instrument_chart(
        request,
        instrument,
        candlesticks=instrument.kind != Instrument.Kind.FUND
        and section.config.get("enable_candlesticks", False),
        source_workspace=_market_scope(section, instrument.pk),
    )
