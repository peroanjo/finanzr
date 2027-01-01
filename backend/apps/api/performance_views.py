from __future__ import annotations

from datetime import date

from django.utils.translation import gettext as _
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.instrument_queries import workspace_instrument_for_workspace as workspace_instrument
from apps.api.market_queries import yahoo_ticker
from apps.api.performance_queries import (
    PerformanceDependencies,
    PerformancePeriod,
)
from apps.api.transaction_queries import (
    transaction_calculation_rows_for_workspace as transaction_calculation_rows,
)
from apps.market_data.fx import rates_to_base
from apps.market_data.yahoo import chart as yahoo_chart
from finanzr.domain.investment_performance import calculate_investment_performance


def _performance_period(
    request: Request,
    *,
    allow_all: bool = False,
) -> PerformancePeriod | Response:
    range_name = request.query_params.get("range", "1y")
    if range_name not in {"6m", "1y", "2y"} and not (allow_all and range_name == "all"):
        range_name = "1y"
    start = request.query_params.get("start")
    end = request.query_params.get("end")
    if bool(start) != bool(end):
        return Response({"error": _("You must provide both a start and an end date")}, status=400)
    if not start or not end:
        return PerformancePeriod(range_name)
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError:
        return Response({"error": _("The period does not contain valid dates")}, status=400)
    if start_date > end_date:
        return Response({"error": _("The start date must be before the end date")}, status=400)
    return PerformancePeriod("custom", start_date, end_date)


def performance_dependencies() -> PerformanceDependencies:
    return PerformanceDependencies(
        transaction_calculation_rows=transaction_calculation_rows,
        workspace_instrument=workspace_instrument,
        yahoo_ticker=yahoo_ticker,
        yahoo_chart=yahoo_chart,
        rates_to_base=rates_to_base,
        calculate_investment_performance=calculate_investment_performance,
    )
