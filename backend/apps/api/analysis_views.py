from __future__ import annotations

from typing import Literal, cast

from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.analysis_queries import portfolio_report
from apps.api.context import workspace
from apps.market_data.fx import CurrencyConversionError
from apps.users.models import User
from finanzr.domain.stocks import calculate_stock_positions


@api_view(["GET"])
def portfolio_analysis(request: Request) -> Response:
    raw_scope = request.query_params.get("scope", "").strip().casefold()
    scope: Literal["portfolio", "overview"] = "overview" if raw_scope == "overview" else "portfolio"
    try:
        return Response(
            portfolio_report(
                workspace(request),
                user=cast(User, request.user),
                ignore_savebacks=request.query_params.get("ignore_savebacks", "").casefold()
                == "true",
                stock_calculator=calculate_stock_positions,
                scope=scope,
            )
        )
    except CurrencyConversionError as exc:
        return Response({"error": exc.public_message}, status=502)
