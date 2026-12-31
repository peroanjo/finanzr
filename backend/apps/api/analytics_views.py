"""REST API endpoints for custom analytics boards, widgets, and ad-hoc queries."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Max, Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.analytics.models import AnalyticsBenchmark, AnalyticsBoard, AnalyticsWidget
from apps.api.analytics_benchmarks import (
    benchmark_row,
    catalog_benchmarks,
    lookup_yahoo_benchmark_meta,
    normalize_ticker,
)
from apps.api.analytics_catalog import (
    GRANULARITIES,
    GROUPING_MODES,
    METRIC_DEFINITIONS,
    SERIES_METRIC_METADATA,
    TIME_RANGES,
    WIDGET_TYPES,
    default_presets,
)
from apps.api.analytics_engine import AnalyticsExecutionContext
from apps.api.context import active_membership
from apps.api.schemas import analytics as schemas
from apps.workspaces.models import WorkspaceMembership


def _can_publish(actor: WorkspaceMembership) -> bool:
    return actor.role in {WorkspaceMembership.Role.OWNER, WorkspaceMembership.Role.EDITOR}


def _can_edit_board(actor: WorkspaceMembership, board: AnalyticsBoard) -> bool:
    if board.visibility == AnalyticsBoard.Visibility.PRIVATE:
        return board.created_by_id == actor.user_id
    return _can_publish(actor)


def _visible_boards(actor: WorkspaceMembership) -> QuerySet[AnalyticsBoard]:
    return (
        AnalyticsBoard.objects.filter(workspace=actor.workspace, archived_at__isnull=True)
        .filter(
            Q(visibility=AnalyticsBoard.Visibility.WORKSPACE)
            | Q(visibility=AnalyticsBoard.Visibility.PRIVATE, created_by_id=actor.user_id)
        )
        .prefetch_related("widgets")
        .order_by("sort_order", "created_at", "id")
    )


def _widget_row(widget: AnalyticsWidget) -> dict[str, Any]:
    return {
        "id": str(widget.pk),
        "board_id": str(widget.board_id),
        "workspace_id": str(widget.workspace_id),
        "title": widget.title,
        "description": widget.description,
        "widget_type": widget.widget_type,
        "layout_span": widget.layout_span,
        "sort_order": widget.sort_order,
        "schema_version": widget.schema_version,
        "definition": widget.definition,
        "created_at": widget.created_at,
        "updated_at": widget.updated_at,
    }


def _board_row(actor: WorkspaceMembership, board: AnalyticsBoard) -> dict[str, Any]:
    widgets = sorted(
        board.widgets.all(), key=lambda item: (item.sort_order, item.created_at, item.pk)
    )
    return {
        "id": str(board.pk),
        "workspace_id": str(board.workspace_id),
        "created_by_id": str(board.created_by_id) if board.created_by_id else None,
        "is_owner": board.created_by_id == actor.user_id,
        "can_edit": _can_edit_board(actor, board),
        "can_publish": _can_publish(actor),
        "visibility": board.visibility,
        "name": board.name,
        "description": board.description,
        "sort_order": board.sort_order,
        "widgets": [_widget_row(widget) for widget in widgets],
        "created_at": board.created_at,
        "updated_at": board.updated_at,
    }


def _normalize_definition(validated: dict[str, Any]) -> dict[str, Any]:
    """Convert serializer validated_data into JSON-serializable native definition."""
    scope = dict(validated.get("scope") or {})
    normalized_scope: dict[str, Any] = {
        "sections": [str(item) for item in scope.get("sections", [])],
        "accounts": [str(item) for item in scope.get("accounts", [])],
        "instruments": [str(item) for item in scope.get("instruments", [])],
        "positions": [
            {
                "account_id": str(item["account_id"]),
                "instrument_id": str(item["instrument_id"]),
            }
            for item in scope.get("positions", [])
        ],
        "projects": [str(item) for item in scope.get("projects", [])],
        "manual_assets": [str(item) for item in scope.get("manual_assets", [])],
        "filters": {
            "asset_classes": list((scope.get("filters") or {}).get("asset_classes", [])),
            "currencies": list((scope.get("filters") or {}).get("currencies", [])),
            "kinds": list((scope.get("filters") or {}).get("kinds", [])),
        },
        "grouping": scope.get("grouping", "instrument"),
    }
    timeframe = dict(validated.get("timeframe") or {})
    normalized_timeframe: dict[str, Any] = {
        "range": timeframe.get("range", "1y"),
        "start": timeframe["start"].isoformat() if timeframe.get("start") else None,
        "end": timeframe["end"].isoformat() if timeframe.get("end") else None,
        "granularity": timeframe.get("granularity", "auto"),
    }
    return {
        "widget_type": validated["widget_type"],
        "scope": normalized_scope,
        "timeframe": normalized_timeframe,
        "metrics": list(validated.get("metrics", [])),
        "series_metric": validated.get("series_metric", "value"),
        "compare_invested": bool(validated.get("compare_invested", False)),
        "breakdown_metric": validated.get("breakdown_metric", "current_value"),
        "chart_style": validated.get("chart_style", "line"),
        "sort_by": validated.get("sort_by", "current_value"),
        "sort_dir": validated.get("sort_dir", "desc"),
        "risk_free_rate": str(validated.get("risk_free_rate", "0")),
        "benchmarks": [str(item).strip() for item in validated.get("benchmarks", []) if item],
        "benchmark_currency_mode": validated.get("benchmark_currency_mode", "base"),
        "compare_benchmark_pme": bool(validated.get("compare_benchmark_pme", True)),
    }


@api_view(["GET"])
def analytics_catalog(request: Request) -> Response:
    actor = active_membership(request)
    context = AnalyticsExecutionContext(actor.workspace)
    return Response(
        {
            "base_currency": context.base_currency,
            "can_publish": _can_publish(actor),
            "metrics": [item.as_dict() for item in METRIC_DEFINITIONS],
            "series_metrics": list(SERIES_METRIC_METADATA),
            "widget_types": list(WIDGET_TYPES),
            "groupings": list(GROUPING_MODES),
            "ranges": list(TIME_RANGES),
            "granularities": list(GRANULARITIES),
            "presets": default_presets(),
            "assets": context.catalog_assets(),
            "benchmarks": catalog_benchmarks(actor.workspace),
        }
    )


@api_view(["GET", "POST"])
def analytics_benchmarks(request: Request) -> Response:
    actor = active_membership(request)
    if request.method == "GET":
        return Response(catalog_benchmarks(actor.workspace))

    if not _can_publish(actor):
        raise PermissionDenied(_("Only workspace owners and editors can add custom benchmarks"))

    serializer = schemas.AnalyticsBenchmarkCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    try:
        ticker = normalize_ticker(data["ticker"])
    except ValueError as exc:
        raise ValidationError({"ticker": _("Invalid Yahoo Finance ticker symbol")}) from exc

    name = data.get("name", "").strip()
    currency = data.get("currency", "").strip().upper()
    if not name or not currency:
        detected_name, detected_currency = lookup_yahoo_benchmark_meta(ticker)
        name = name or detected_name
        currency = currency or detected_currency

    if AnalyticsBenchmark.objects.filter(workspace=actor.workspace, ticker=ticker).exists():
        raise ValidationError({"ticker": _("This benchmark ticker is already saved")})

    item = AnalyticsBenchmark.objects.create(
        workspace=actor.workspace,
        created_by=actor.user,
        name=name[:160],
        ticker=ticker,
        currency=currency[:3] or "USD",
        return_type=data.get("return_type", AnalyticsBenchmark.ReturnType.PRICE_RETURN),
    )
    return Response(benchmark_row(item), status=201)


@api_view(["DELETE"])
def analytics_benchmark_detail(request: Request, benchmark_id: UUID) -> Response:
    actor = active_membership(request)
    item = get_object_or_404(AnalyticsBenchmark, pk=benchmark_id, workspace=actor.workspace)
    if not _can_publish(actor):
        raise PermissionDenied(_("Only workspace owners and editors can delete custom benchmarks"))
    item.delete()
    return Response(status=204)


@api_view(["POST"])
def analytics_query(request: Request) -> Response:
    actor = active_membership(request)
    serializer = schemas.AnalyticsDefinitionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    definition = _normalize_definition(serializer.validated_data)
    context = AnalyticsExecutionContext(actor.workspace)
    return Response(context.execute(definition))


@api_view(["GET", "POST"])
def analytics_boards(request: Request) -> Response:
    actor = active_membership(request)
    if request.method == "GET":
        rows = _visible_boards(actor)
        return Response([_board_row(actor, board) for board in rows])

    serializer = schemas.AnalyticsBoardCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    visibility = data["visibility"]
    if visibility == AnalyticsBoard.Visibility.WORKSPACE and not _can_publish(actor):
        raise PermissionDenied(_("Only workspace owners and editors can publish shared boards"))

    name = data["name"].strip()
    if not name:
        raise ValidationError({"name": _("Board name is required")})

    next_order = (
        AnalyticsBoard.objects.filter(
            workspace=actor.workspace, archived_at__isnull=True
        ).aggregate(max_order=Max("sort_order"))["max_order"]
        or -1
    ) + 1
    board = AnalyticsBoard.objects.create(
        workspace=actor.workspace,
        created_by=actor.user,
        visibility=visibility,
        name=name,
        description=data.get("description", "").strip(),
        sort_order=next_order,
    )
    return Response(_board_row(actor, board), status=201)


@api_view(["GET", "PATCH", "DELETE"])
def analytics_board_detail(request: Request, board_id: UUID) -> Response:
    actor = active_membership(request)
    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    if request.method == "GET":
        return Response(_board_row(actor, board))

    if not _can_edit_board(actor, board):
        raise PermissionDenied(_("Insufficient permissions to edit this board"))

    if request.method == "DELETE":
        board.delete()
        return Response(status=204)

    serializer = schemas.AnalyticsBoardUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    if "visibility" in data and data["visibility"] != board.visibility:
        target_vis = data["visibility"]
        if target_vis == AnalyticsBoard.Visibility.WORKSPACE:
            if not _can_publish(actor):
                raise PermissionDenied(
                    _("Only workspace owners and editors can publish shared boards")
                )
        else:
            # Making a workspace board private assigns it to the acting user if they are
            # the workspace owner or the original creator.
            if (
                actor.role != WorkspaceMembership.Role.OWNER
                and board.created_by_id != actor.user_id
            ):
                raise PermissionDenied(
                    _("Only the board author or a workspace owner can make a shared board private")
                )
            board.created_by = actor.user
        board.visibility = target_vis

    if "name" in data:
        name = data["name"].strip()
        if not name:
            raise ValidationError({"name": _("Board name is required")})
        board.name = name
    if "description" in data:
        board.description = data["description"].strip()
    if "sort_order" in data:
        board.sort_order = data["sort_order"]
    board.save()
    return Response(_board_row(actor, board))


@api_view(["GET"])
def analytics_board_execute(request: Request, board_id: UUID) -> Response:
    actor = active_membership(request)
    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    context = AnalyticsExecutionContext(actor.workspace)
    results: dict[str, Any] = {}
    widgets = sorted(
        board.widgets.all(), key=lambda item: (item.sort_order, item.created_at, item.pk)
    )
    for widget in widgets:
        results[str(widget.pk)] = context.execute(widget.definition)
    return Response(
        {
            "board": _board_row(actor, board),
            "base_currency": context.base_currency,
            "results": results,
        }
    )


@api_view(["POST"])
def analytics_widgets(request: Request, board_id: UUID) -> Response:
    actor = active_membership(request)
    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    if not _can_edit_board(actor, board):
        raise PermissionDenied(_("Insufficient permissions to edit this board"))

    serializer = schemas.AnalyticsWidgetCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    title = data["title"].strip()
    if not title:
        raise ValidationError({"title": _("Widget title is required")})

    definition = _normalize_definition(data["definition"])
    next_order = (
        AnalyticsWidget.objects.filter(board=board).aggregate(max_order=Max("sort_order"))[
            "max_order"
        ]
        or -1
    ) + 1
    widget = AnalyticsWidget.objects.create(
        workspace=actor.workspace,
        board=board,
        title=title,
        description=data.get("description", "").strip(),
        widget_type=definition["widget_type"],
        layout_span=data.get("layout_span", AnalyticsWidget.LayoutSpan.HALF),
        sort_order=next_order,
        schema_version=1,
        definition=definition,
    )
    return Response(_widget_row(widget), status=201)


@api_view(["PATCH", "DELETE"])
def analytics_widget_detail(request: Request, board_id: UUID, widget_id: UUID) -> Response:
    actor = active_membership(request)
    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    if not _can_edit_board(actor, board):
        raise PermissionDenied(_("Insufficient permissions to edit this board"))

    widget = get_object_or_404(
        AnalyticsWidget, pk=widget_id, board=board, workspace=actor.workspace
    )
    if request.method == "DELETE":
        widget.delete()
        return Response(status=204)

    serializer = schemas.AnalyticsWidgetUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if "title" in data:
        title = data["title"].strip()
        if not title:
            raise ValidationError({"title": _("Widget title is required")})
        widget.title = title
    if "description" in data:
        widget.description = data["description"].strip()
    if "layout_span" in data:
        widget.layout_span = data["layout_span"]
    if "sort_order" in data:
        widget.sort_order = data["sort_order"]
    if "definition" in data:
        definition = _normalize_definition(data["definition"])
        widget.definition = definition
        widget.widget_type = definition["widget_type"]
    widget.save()
    return Response(_widget_row(widget))


@api_view(["POST"])
@transaction.atomic
def analytics_widget_reorder(request: Request, board_id: UUID) -> Response:
    actor = active_membership(request)
    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    if not _can_edit_board(actor, board):
        raise PermissionDenied(_("Insufficient permissions to edit this board"))

    serializer = schemas.AnalyticsWidgetReorderSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    widget_ids: list[UUID] = serializer.validated_data["widget_ids"]
    existing = {widget.pk: widget for widget in board.widgets.all()}
    if len(widget_ids) != len(existing) or set(widget_ids) != set(existing):
        raise ValidationError({"widget_ids": _("Widget order must include every board widget")})

    for index, widget_id in enumerate(widget_ids):
        widget = existing[widget_id]
        if widget.sort_order != index:
            widget.sort_order = index
            widget.save(update_fields=("sort_order", "updated_at"))

    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    return Response(_board_row(actor, board))


@api_view(["GET"])
def analytics_widget_execute(request: Request, board_id: UUID, widget_id: UUID) -> Response:
    actor = active_membership(request)
    board = get_object_or_404(_visible_boards(actor), pk=board_id)
    widget = get_object_or_404(
        AnalyticsWidget, pk=widget_id, board=board, workspace=actor.workspace
    )
    context = AnalyticsExecutionContext(actor.workspace)
    return Response(context.execute(widget.definition))
