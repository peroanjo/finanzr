from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import OuterRef, QuerySet, Subquery
from django.utils.translation import gettext as _

from apps.accounts.models import Account
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.market_data_projection import (
    price_calculation_row,
    price_row,
)
from apps.api.projection import select_identifier
from apps.api.report_fx import ReportFx
from apps.api.sharing import (
    market_scopes_for_workspace,
    scoped_market_rows,
)
from apps.market_data.fx import normalize_currency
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


def market_price_scopes(
    current_workspace: Workspace, kind: str, accounts: QuerySet[Account] | None
) -> dict[UUID, Workspace]:
    instruments = (
        workspace_instruments_for_workspace(current_workspace, kind)
        if accounts is None
        else Instrument.objects.filter(kind=kind, transactions__account__in=accounts).distinct()
    )
    return market_scopes_for_workspace(
        current_workspace, instruments.order_by().values_list("pk", flat=True), accounts=accounts
    )


def selected_prices_in_scopes(
    scopes: dict[UUID, Workspace],
) -> list[MarketPrice | WorkspaceMarketPriceOverride]:
    selected = _provider_market_prices(scopes)
    overrides = (
        scoped_market_rows(WorkspaceMarketPriceOverride, scopes)
        .select_related("instrument")
        .prefetch_related("instrument__identifiers")
    )
    return _apply_market_overrides(selected, overrides)


def _provider_market_prices(
    instrument_ids: Iterable[UUID],
) -> dict[UUID, MarketPrice | WorkspaceMarketPriceOverride]:
    latest_provider_price_id = Subquery(
        MarketPrice.objects.filter(
            instrument_id=OuterRef("pk"),
            granularity=MarketPrice.Granularity.SPOT,
        )
        .order_by("-quoted_at", "-created_at")
        .values("pk")[:1]
    )
    latest_provider_price_ids = (
        Instrument.objects.filter(pk__in=instrument_ids)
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
    return {provider_price.instrument_id: provider_price for provider_price in queryset}


def _apply_market_overrides(
    selected: dict[UUID, MarketPrice | WorkspaceMarketPriceOverride],
    overrides: Iterable[WorkspaceMarketPriceOverride],
) -> list[MarketPrice | WorkspaceMarketPriceOverride]:
    for override in overrides:
        existing = selected.get(override.instrument_id)
        if existing is None or override.quoted_at >= existing.quoted_at:
            selected[override.instrument_id] = override
    return list(selected.values())


def price_rows_in_scopes(
    current_workspace: Workspace, scopes: dict[UUID, Workspace]
) -> list[dict[str, Any]]:
    selected_prices = selected_prices_in_scopes(scopes)
    fx = ReportFx(persist=True)
    base_currency = normalize_currency(current_workspace.base_currency)

    rows = []
    for selected_price in selected_prices:
        conversion = fx.conversion(
            scopes[selected_price.instrument_id],
            selected_price.currency,
            selected_price.quoted_at.date(),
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


def calculation_price_rows_for_workspace(
    current_workspace: Workspace,
    kind: str,
    *,
    scopes: dict[UUID, Workspace] | None = None,
    fx: ReportFx | None = None,
) -> list[dict[str, Any]]:
    """Return the private transitional price shape used by domain calculators."""
    if scopes is None:
        scopes = market_price_scopes(current_workspace, kind, None)
    selected_prices = selected_prices_in_scopes(scopes)
    if fx is None:
        fx = ReportFx(persist=True)
    base_currency = normalize_currency(current_workspace.base_currency)
    rows = []
    for selected_price in selected_prices:
        conversion = fx.conversion(
            scopes[selected_price.instrument_id],
            selected_price.currency,
            selected_price.quoted_at.date(),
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
