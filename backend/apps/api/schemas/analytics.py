"""Request and response serializers for custom analytics boards and widgets."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.api.analytics_catalog import (
    BENCHMARK_CURRENCY_MODES,
    BENCHMARK_RETURN_TYPES,
    BOARD_VISIBILITIES,
    CHART_STYLES,
    GRANULARITIES,
    GROUPING_MODES,
    LAYOUT_SPANS,
    METRIC_KEYS,
    SERIES_METRICS,
    TIME_RANGES,
    WIDGET_TYPES,
)
from apps.api.schemas.common import StrictSerializer


class AnalyticsPositionRefSerializer(StrictSerializer):
    account_id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()


class AnalyticsScopeFiltersSerializer(StrictSerializer):
    asset_classes = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, default=list
    )
    currencies = serializers.ListField(
        child=serializers.CharField(max_length=8), required=False, default=list
    )
    kinds = serializers.ListField(
        child=serializers.CharField(max_length=32), required=False, default=list
    )


class AnalyticsScopeSerializer(StrictSerializer):
    sections = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    accounts = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    instruments = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    positions = AnalyticsPositionRefSerializer(many=True, required=False, default=list)
    projects = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    manual_assets = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list
    )
    filters = AnalyticsScopeFiltersSerializer(required=False)
    grouping = serializers.ChoiceField(choices=GROUPING_MODES, required=False, default="instrument")


class AnalyticsTimeframeSerializer(StrictSerializer):
    range = serializers.ChoiceField(choices=TIME_RANGES, required=False, default="1y")
    start = serializers.DateField(required=False, allow_null=True)
    end = serializers.DateField(required=False, allow_null=True)
    granularity = serializers.ChoiceField(choices=GRANULARITIES, required=False, default="auto")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        start = attrs.get("start")
        end = attrs.get("end")
        if start and end and start > end:
            raise serializers.ValidationError({"end": "End date must be on or after start date."})
        return attrs


class AnalyticsDefinitionSerializer(StrictSerializer):
    widget_type = serializers.ChoiceField(choices=WIDGET_TYPES)
    scope = AnalyticsScopeSerializer(required=False)
    timeframe = AnalyticsTimeframeSerializer(required=False)
    metrics = serializers.ListField(
        child=serializers.ChoiceField(choices=METRIC_KEYS),
        required=False,
        default=list,
    )
    series_metric = serializers.ChoiceField(choices=SERIES_METRICS, required=False, default="value")
    compare_invested = serializers.BooleanField(required=False, default=False)
    breakdown_metric = serializers.ChoiceField(
        choices=("current_value", "invested_capital"),
        required=False,
        default="current_value",
    )
    chart_style = serializers.ChoiceField(choices=CHART_STYLES, required=False, default="line")
    sort_by = serializers.ChoiceField(
        choices=("label", *METRIC_KEYS), required=False, default="current_value"
    )
    sort_dir = serializers.ChoiceField(choices=("asc", "desc"), required=False, default="desc")
    risk_free_rate = serializers.DecimalField(
        max_digits=6, decimal_places=4, required=False, default=Decimal("0")
    )
    benchmarks = serializers.ListField(
        child=serializers.CharField(max_length=80),
        required=False,
        default=list,
        max_length=5,
    )
    benchmark_currency_mode = serializers.ChoiceField(
        choices=BENCHMARK_CURRENCY_MODES, required=False, default="base"
    )
    compare_benchmark_pme = serializers.BooleanField(required=False, default=True)


class AnalyticsBenchmarkCreateSerializer(StrictSerializer):
    ticker = serializers.CharField(max_length=40)
    name = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    currency = serializers.CharField(max_length=3, required=False, allow_blank=True, default="")
    return_type = serializers.ChoiceField(
        choices=BENCHMARK_RETURN_TYPES, required=False, default="price_return"
    )


class AnalyticsBenchmarkResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    ref = serializers.CharField()
    name = serializers.CharField()
    ticker = serializers.CharField()
    currency = serializers.CharField()
    return_type = serializers.ChoiceField(choices=BENCHMARK_RETURN_TYPES)
    created_by_id = serializers.UUIDField(allow_null=True)


class AnalyticsBoardCreateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(
        max_length=500, required=False, allow_blank=True, default=""
    )
    visibility = serializers.ChoiceField(
        choices=BOARD_VISIBILITIES, required=False, default="private"
    )


class AnalyticsBoardUpdateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120, required=False)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)
    visibility = serializers.ChoiceField(choices=BOARD_VISIBILITIES, required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)


class AnalyticsWidgetCreateSerializer(StrictSerializer):
    title = serializers.CharField(max_length=120)
    description = serializers.CharField(
        max_length=500, required=False, allow_blank=True, default=""
    )
    layout_span = serializers.ChoiceField(choices=LAYOUT_SPANS, required=False, default="half")
    definition = AnalyticsDefinitionSerializer()


class AnalyticsWidgetUpdateSerializer(StrictSerializer):
    title = serializers.CharField(max_length=120, required=False)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)
    layout_span = serializers.ChoiceField(choices=LAYOUT_SPANS, required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    definition = AnalyticsDefinitionSerializer(required=False)


class AnalyticsWidgetReorderSerializer(StrictSerializer):
    widget_ids = serializers.ListField(child=serializers.UUIDField())


class AnalyticsWidgetResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    board_id = serializers.UUIDField()
    workspace_id = serializers.UUIDField()
    title = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    widget_type = serializers.ChoiceField(choices=WIDGET_TYPES)
    layout_span = serializers.ChoiceField(choices=LAYOUT_SPANS)
    sort_order = serializers.IntegerField(min_value=0)
    schema_version = serializers.IntegerField(min_value=1)
    definition = serializers.DictField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class AnalyticsBoardResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    workspace_id = serializers.UUIDField()
    created_by_id = serializers.UUIDField(allow_null=True)
    is_owner = serializers.BooleanField()
    can_edit = serializers.BooleanField()
    can_publish = serializers.BooleanField()
    visibility = serializers.ChoiceField(choices=BOARD_VISIBILITIES)
    name = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    sort_order = serializers.IntegerField(min_value=0)
    widgets = AnalyticsWidgetResponseSerializer(many=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class AnalyticsQueryResponseSerializer(serializers.Serializer[dict[str, Any]]):
    widget_type = serializers.ChoiceField(choices=WIDGET_TYPES)
    base_currency = serializers.CharField()
    effective_granularity = serializers.ChoiceField(choices=("day", "month", "snapshot"))
    start_date = serializers.DateField(allow_null=True)
    end_date = serializers.DateField(allow_null=True)
    matched_assets = serializers.IntegerField(min_value=0)
    ignored_references = serializers.IntegerField(min_value=0)
    notices = serializers.ListField(child=serializers.CharField())
    data = serializers.DictField()  # type: ignore[assignment]


class AnalyticsBoardExecuteResponseSerializer(serializers.Serializer[dict[str, Any]]):
    board = AnalyticsBoardResponseSerializer()
    base_currency = serializers.CharField()
    results = serializers.DictField(child=AnalyticsQueryResponseSerializer())


class AnalyticsCatalogResponseSerializer(serializers.Serializer[dict[str, Any]]):
    base_currency = serializers.CharField()
    can_publish = serializers.BooleanField()
    metrics = serializers.ListField(child=serializers.DictField())
    series_metrics = serializers.ListField(child=serializers.DictField())
    widget_types = serializers.ListField(child=serializers.CharField())
    groupings = serializers.ListField(child=serializers.CharField())
    ranges = serializers.ListField(child=serializers.CharField())
    granularities = serializers.ListField(child=serializers.CharField())
    presets = serializers.ListField(child=serializers.DictField())
    assets = serializers.DictField()
    benchmarks = serializers.DictField()
