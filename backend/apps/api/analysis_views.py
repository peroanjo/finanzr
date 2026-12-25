from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.analysis_queries import asset_analysis, portfolio_report
from apps.api.context import workspace
from apps.api.transaction_queries import selected_traded_account
from apps.market_data.fx import CurrencyConversionError
from finanzr.domain.stocks import calculate_stock_positions


def analysis(request: Request, kind: str) -> Response:
    try:
        selected_account = selected_traded_account(request, kind)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)
    try:
        return Response(
            asset_analysis(
                workspace(request),
                kind,
                selected_account,
                ignore_savebacks=request.query_params.get("ignore_savebacks", "").casefold()
                == "true",
                stock_calculator=calculate_stock_positions,
            )
        )
    except CurrencyConversionError as exc:
        return Response({"error": exc.public_message}, status=502)


@api_view(["GET"])
def fund_analysis(request: Request) -> Response:
    return analysis(request, "fund")


@api_view(["GET"])
def stock_analysis(request: Request) -> Response:
    return analysis(request, "stock")


@api_view(["GET"])
def crypto_analysis(request: Request) -> Response:
    return analysis(request, "crypto")


@api_view(["GET"])
def portfolio_analysis(request: Request) -> Response:
    try:
        return Response(
            portfolio_report(
                workspace(request),
                ignore_savebacks=request.query_params.get("ignore_savebacks", "").casefold()
                == "true",
                stock_calculator=calculate_stock_positions,
            )
        )
    except CurrencyConversionError as exc:
        return Response({"error": exc.public_message}, status=502)
