from __future__ import annotations

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import TimeStampedModel, UUIDModel
from apps.workspaces.models import Workspace


class AnalyticsBoard(TimeStampedModel):
    """Workspace-scoped custom analytics board with private or workspace visibility."""

    class Visibility(models.TextChoices):
        PRIVATE = "private", _("Private")
        WORKSPACE = "workspace", _("Workspace")

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="analytics_boards",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="analytics_boards",
    )
    visibility = models.CharField(
        max_length=16,
        choices=Visibility.choices,
        default=Visibility.PRIVATE,
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("sort_order", "created_at", "id")
        indexes = [
            models.Index(
                fields=("workspace", "visibility", "archived_at", "sort_order"),
                name="analytics_board_ws_vis_idx",
            ),
            models.Index(
                fields=("workspace", "created_by", "visibility", "archived_at"),
                name="analytics_board_ws_owner_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.visibility})"


class AnalyticsWidget(TimeStampedModel):
    """Declarative chart, breakdown, KPI, or metric table attached to an AnalyticsBoard."""

    class WidgetType(models.TextChoices):
        TIME_SERIES = "time_series", _("Time series")
        BREAKDOWN = "breakdown", _("Breakdown")
        TABLE = "table", _("Table")
        KPI = "kpi", _("KPI summary")

    class LayoutSpan(models.TextChoices):
        HALF = "half", _("Half width")
        FULL = "full", _("Full width")

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="analytics_widgets",
    )
    board = models.ForeignKey(
        AnalyticsBoard,
        on_delete=models.CASCADE,
        related_name="widgets",
    )
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    widget_type = models.CharField(max_length=24, choices=WidgetType.choices)
    layout_span = models.CharField(
        max_length=8,
        choices=LayoutSpan.choices,
        default=LayoutSpan.HALF,
    )
    sort_order = models.PositiveIntegerField(default=0)
    schema_version = models.PositiveSmallIntegerField(default=1)
    definition = models.JSONField(default=dict, encoder=DjangoJSONEncoder)

    class Meta:
        ordering = ("sort_order", "created_at", "id")
        indexes = [
            models.Index(
                fields=("board", "sort_order"),
                name="analytics_widget_board_ord_idx",
            ),
            models.Index(
                fields=("workspace", "board"),
                name="analytics_widget_ws_board_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} [{self.widget_type}]"


class AnalyticsBenchmark(TimeStampedModel):
    """Workspace-saved reference index or external ticker used for comparisons."""

    class ReturnType(models.TextChoices):
        TOTAL_RETURN = "total_return", _("Total return")
        PRICE_RETURN = "price_return", _("Price return")

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="analytics_benchmarks",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="analytics_benchmarks",
    )
    name = models.CharField(max_length=160)
    ticker = models.CharField(max_length=40)
    currency = models.CharField(max_length=3, default="USD")
    return_type = models.CharField(
        max_length=16,
        choices=ReturnType.choices,
        default=ReturnType.PRICE_RETURN,
    )

    class Meta:
        ordering = ("name", "ticker", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "ticker"),
                name="analytics_benchmark_ws_ticker_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.ticker})"


class BenchmarkPrice(UUIDModel):
    """Global daily close cache for benchmark Yahoo tickers (public market data only)."""

    ticker = models.CharField(max_length=40)
    price_date = models.DateField()
    close = models.DecimalField(max_digits=24, decimal_places=10)
    currency = models.CharField(max_length=3, default="USD")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("ticker", "price_date")
        constraints = [
            models.UniqueConstraint(
                fields=("ticker", "price_date"),
                name="analytics_benchmark_price_uniq",
            )
        ]
        indexes = [
            models.Index(
                fields=("ticker", "price_date"),
                name="analytics_bench_px_date_idx",
            )
        ]

    def __str__(self) -> str:
        return f"{self.ticker} @ {self.price_date}: {self.close} {self.currency}"
