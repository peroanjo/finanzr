from __future__ import annotations

from datetime import date

from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.context import workspace
from apps.api.instrument_queries import workspace_instrument_for_workspace as workspace_instrument
from apps.api.market_queries import yahoo_ticker
from apps.api.performance_queries import (
    PERFORMANCE_KINDS,
    PerformanceDependencies,
    PerformancePeriod,
    investment_performance_report,
)
from apps.api.transaction_queries import selected_traded_account
from apps.api.transaction_queries import (
    transaction_calculation_rows_for_workspace as transaction_calculation_rows,
)
from apps.market_data.fx import rates_to_base
from apps.market_data.yahoo import chart as yahoo_chart
from finanzr.domain.investment_performance import calculate_investment_performance


def _performance_period(
    request: Request,
) -> PerformancePeriod | Response:
    range_name = request.query_params.get("range", "1y")
    if range_name not in {"6m", "1y", "2y"}:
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


def investment_performance(request: Request, kind: str) -> Response:
    if kind not in PERFORMANCE_KINDS:
        return Response({"error": _("The investment type is not valid")}, status=400)
    try:
        selected_account = selected_traded_account(request, kind)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)
    period = _performance_period(request)
    if isinstance(period, Response):
        return period

    return Response(
        investment_performance_report(
            workspace(request),
            kind,
            selected_account,
            period=period,
            ignore_savebacks=request.query_params.get("ignore_savebacks", "").casefold() == "true",
            dependencies=PerformanceDependencies(
                transaction_calculation_rows=transaction_calculation_rows,
                workspace_instrument=workspace_instrument,
                yahoo_ticker=yahoo_ticker,
                yahoo_chart=yahoo_chart,
                rates_to_base=rates_to_base,
                calculate_investment_performance=calculate_investment_performance,
            ),
        )
    )


@api_view(["GET"])
def investment_performance_view(request: Request, kind: str) -> Response:
    return investment_performance(request, kind)
