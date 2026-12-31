from django.contrib import admin

from .models import AnalyticsBenchmark, AnalyticsBoard, AnalyticsWidget, BenchmarkPrice


@admin.register(AnalyticsBoard)
class AnalyticsBoardAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "workspace", "visibility", "created_by", "sort_order", "archived_at")
    list_filter = ("visibility", "archived_at")
    search_fields = ("name", "workspace__name")


@admin.register(AnalyticsWidget)
class AnalyticsWidgetAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("title", "board", "widget_type", "layout_span", "sort_order", "schema_version")
    list_filter = ("widget_type", "layout_span")
    search_fields = ("title", "board__name")


@admin.register(AnalyticsBenchmark)
class AnalyticsBenchmarkAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "ticker", "currency", "return_type", "workspace")
    list_filter = ("return_type", "currency")
    search_fields = ("name", "ticker", "workspace__name")


@admin.register(BenchmarkPrice)
class BenchmarkPriceAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("ticker", "price_date", "close", "currency", "updated_at")
    search_fields = ("ticker",)
