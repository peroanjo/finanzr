from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.context import workspace
from apps.api.market_queries import yahoo_ticker
from apps.api.projection import number
from apps.api.sharing import market_scope
from apps.market_data.fx import (
    CurrencyConversionError,
    normalize_currency,
    rate_to_base,
    rates_to_base,
)
from apps.market_data.history import (
    get_instrument_chart,
    invalidate_instrument_chart_freshness,
)
from apps.market_data.models import (
    Instrument,
    MarketPrice,
    StockSplit,
)
from apps.market_data.yahoo import (
    MarketDataError,
    quote_price,
)
from apps.market_data.yahoo import (
    chart as yahoo_chart,
)
from apps.workspaces.models import Workspace

SUPPORTED_MARKET_CHART_INTERVALS = {"15m", "1h", "4h", "1d", "1wk", "1mo"}


def _market_point_date(value: object) -> date:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()


def _stock_split_row(split: StockSplit) -> dict[str, Any]:
    """Return the native public representation of a stock split."""
    return {
        "id": str(split.id),
        "instrument_id": str(split.instrument_id),
        "effective_date": split.effective_date.isoformat(),
        "ratio": number(split.ratio),
        "source": split.source,
    }


def instrument_chart(
    request: Request,
    instrument: Instrument,
    *,
    candlesticks: bool,
    source_workspace: Workspace | None = None,
) -> Response:
    try:
        ticker = yahoo_ticker(instrument)
        interval = request.query_params.get("interval", "1d")
        meta, points = get_instrument_chart(
            instrument,
            ticker,
            range_name=request.query_params.get("range", "1y"),
            interval=interval if interval in SUPPORTED_MARKET_CHART_INTERVALS else "1d",
            start=request.query_params.get("start"),
            end=request.query_params.get("end"),
            fetch_chart=yahoo_chart,
        )
        currency = normalize_currency(meta.get("currency") or "EUR")
        base_currency = normalize_currency(workspace(request).base_currency)
        point_dates = [_market_point_date(row["fecha"]) for row in points]
        try:
            conversions = rates_to_base(
                currency,
                base_currency,
                point_dates,
                workspace=source_workspace or market_scope(request, instrument.pk),
            )
        except CurrencyConversionError as exc:
            return Response({"error": str(exc)}, status=502)
        if not candlesticks:
            data = [
                {
                    "date": row["fecha"],
                    "close": round(
                        float(row["precio"] if "precio" in row else row["close"])
                        * float(conversions[point_date].rate),
                        6,
                    ),
                }
                for row, point_date in zip(points, point_dates, strict=True)
            ]
        else:
            data = [
                {
                    "date": row["fecha"],
                    **{
                        key: round(
                            float(row[key]) * float(conversions[point_date].rate),
                            6,
                        )
                        for key in ("open", "high", "low", "close")
                    },
                }
                for row, point_date in zip(points, point_dates, strict=True)
            ]
        return Response(
            {
                "instrument_id": str(instrument.id),
                "ticker": ticker,
                "currency": currency,
                "base_currency": base_currency,
                "range": request.query_params.get("range", "1y"),
                "data": data,
            }
        )
    except MarketDataError as exc:
        return Response({"error": str(exc)}, status=502)


def fetch_instrument_prices(
    request: Request,
    instruments: Iterable[Instrument],
    *,
    scopes: dict[UUID, Workspace] | None = None,
) -> Response:
    base_currency = normalize_currency(workspace(request).base_currency)
    results = []
    refreshed_ids: list[UUID] = []
    for instrument in instruments:
        result: dict[str, Any] = {
            "instrument_id": str(instrument.id),
            "base_close": None,
            "close": None,
            "currency": None,
            "ticker": None,
            "error": None,
        }
        try:
            ticker = yahoo_ticker(instrument)
            original, raw_currency = quote_price(ticker)
            currency = normalize_currency(raw_currency)
            conversion = rate_to_base(
                currency,
                base_currency,
                timezone.localdate(),
                workspace=(
                    scopes[instrument.pk]
                    if scopes is not None
                    else market_scope(request, instrument.pk)
                ),
            )
            conversion_rate = conversion.rate
            price_base = Decimal(str(original)) * conversion_rate
            with transaction.atomic():
                locked = Instrument.objects.select_for_update(no_key=True).get(pk=instrument.pk)
                if locked.quote_currency != currency:
                    locked.quote_currency = currency
                    locked.save(update_fields=("quote_currency", "updated_at"))
                MarketPrice.objects.filter(
                    instrument=locked, granularity="spot", source="yahoo"
                ).delete()
                MarketPrice.objects.create(
                    instrument=locked,
                    quoted_at=timezone.now(),
                    granularity="spot",
                    close=original,
                    currency=currency,
                    source="yahoo",
                )
            refreshed_ids.append(instrument.pk)
            result.update(
                ticker=ticker,
                base_close=number(round(price_base, 6)),
                close=number(original),
                currency=currency,
            )
        except (MarketDataError, CurrencyConversionError) as exc:
            result["error"] = str(exc)
        results.append(result)
    invalidate_instrument_chart_freshness(refreshed_ids)
    return Response({"results": results})
