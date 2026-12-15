from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils.translation import gettext as _
from rest_framework.request import Request

from apps.api.context import workspace
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.market_data_projection import (
    price_calculation_row,
    price_row,
)
from apps.api.projection import select_identifier
from apps.api.sharing import market_scope_for_workspace, visible_market_rows_for_workspace
from apps.market_data.fx import (
    normalize_currency,
    rate_to_base,
)
from apps.market_data.locking import instrument_identifier_lock_keys, lock_logical_keys
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceMarketPriceOverride,
)
from apps.market_data.yahoo import (
    MarketDataError,
    search,
)
from apps.workspaces.models import Workspace


def _selected_market_prices(
    current_workspace: Workspace, kind: str
) -> list[MarketPrice | WorkspaceMarketPriceOverride]:
    instruments = workspace_instruments_for_workspace(current_workspace, kind)
    latest_provider_price_id = Subquery(
        MarketPrice.objects.filter(
            instrument_id=OuterRef("pk"),
            granularity=MarketPrice.Granularity.SPOT,
        )
        .order_by("-quoted_at", "-created_at")
        .values("pk")[:1]
    )
    visible_instrument_ids = instruments.order_by().values("pk")
    latest_provider_price_ids = (
        Instrument.objects.filter(pk__in=visible_instrument_ids)
        .order_by()
        .annotate(latest_price_id=latest_provider_price_id)
        .values("latest_price_id")
    )
    queryset = (
        MarketPrice.objects.select_related("instrument")
        .prefetch_related("instrument__identifiers")
        .filter(pk__in=latest_provider_price_ids)
        .order_by("instrument_id")
    )
    selected: dict[Any, MarketPrice | WorkspaceMarketPriceOverride] = {
        provider_price.instrument_id: provider_price for provider_price in queryset
    }
    overrides = (
        visible_market_rows_for_workspace(current_workspace, WorkspaceMarketPriceOverride)
        .select_related("instrument")
        .prefetch_related("instrument__identifiers")
        .filter(
            instrument__in=instruments,
        )
    )
    for override in overrides:
        existing = selected.get(override.instrument_id)
        if existing is None or override.quoted_at >= existing.quoted_at:
            selected[override.instrument_id] = override
    return list(selected.values())


def price_rows(request: Request, kind: str) -> list[dict[str, Any]]:
    current_workspace = workspace(request)
    selected_prices = _selected_market_prices(current_workspace, kind)
    base_currency = normalize_currency(current_workspace.base_currency)

    rows = []
    for selected_price in selected_prices:
        conversion = rate_to_base(
            selected_price.currency,
            base_currency,
            selected_price.quoted_at.date(),
            workspace=market_scope_for_workspace(current_workspace, selected_price.instrument_id),
        )
        rows.append(
            price_row(
                selected_price,
                converted_price=selected_price.close * conversion.rate,
                base_currency=base_currency,
                fx_rate=conversion.rate,
                fx_rate_date=conversion.rate_date,
                fx_source=conversion.source,
            )
        )
    return rows


def calculation_price_rows(request: Request, kind: str) -> list[dict[str, Any]]:
    return calculation_price_rows_for_workspace(workspace(request), kind)


def calculation_price_rows_for_workspace(
    current_workspace: Workspace, kind: str
) -> list[dict[str, Any]]:
    """Return the private transitional price shape used by domain calculators."""
    selected_prices = _selected_market_prices(current_workspace, kind)
    base_currency = normalize_currency(current_workspace.base_currency)
    rows = []
    for selected_price in selected_prices:
        conversion = rate_to_base(
            selected_price.currency,
            base_currency,
            selected_price.quoted_at.date(),
            workspace=market_scope_for_workspace(current_workspace, selected_price.instrument_id),
        )
        rows.append(
            price_calculation_row(
                selected_price,
                converted_price=selected_price.close * conversion.rate,
                base_currency=base_currency,
                fx_rate=conversion.rate,
                fx_rate_date=conversion.rate_date,
                fx_source=conversion.source,
            )
        )
    return rows


def yahoo_ticker(instrument: Instrument) -> str:
    identity = select_identifier(instrument.identifiers.all(), InstrumentIdentifier.Scheme.YAHOO)
    if identity and identity.value:
        return identity.value
    isin = select_identifier(instrument.identifiers.all(), InstrumentIdentifier.Scheme.ISIN)
    if not isin:
        raise MarketDataError(_("The instrument does not have a ticker configured"))
    found = search(isin.value)
    ticker = str(found.get("ticker", "")).strip()
    if not ticker or len(ticker) > 120:
        raise MarketDataError(_("The market-data provider returned an invalid ticker"))
    with transaction.atomic():
        lock_logical_keys(
            [
                *instrument_identifier_lock_keys(InstrumentIdentifier.Scheme.ISIN, isin.value),
                *instrument_identifier_lock_keys(InstrumentIdentifier.Scheme.YAHOO, ticker),
            ]
        )
        locked_instrument = Instrument.objects.select_for_update().get(pk=instrument.pk)
        current = select_identifier(
            InstrumentIdentifier.objects.select_for_update().filter(
                instrument=locked_instrument,
                scheme=InstrumentIdentifier.Scheme.YAHOO,
            ),
            InstrumentIdentifier.Scheme.YAHOO,
        )
        if current and current.value:
            return current.value
        ticker_owner = (
            InstrumentIdentifier.objects.select_for_update()
            .filter(scheme=InstrumentIdentifier.Scheme.YAHOO, value=ticker, venue="")
            .exclude(instrument=locked_instrument)
            .first()
        )
        if ticker_owner:
            raise MarketDataError(_("The ticker already belongs to another asset"))
        InstrumentIdentifier.objects.update_or_create(
            instrument=locked_instrument,
            scheme=InstrumentIdentifier.Scheme.YAHOO,
            defaults={"value": ticker, "venue": ""},
        )
    return ticker
