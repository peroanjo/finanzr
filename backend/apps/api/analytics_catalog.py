"""Metric catalog, presets, and schema constants for custom analytics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.analytics.models import AnalyticsBenchmark, AnalyticsBoard, AnalyticsWidget

ENGINE_BALANCE = "balance_accounts"
ENGINE_TRADED = "traded_portfolio"
ENGINE_CASHFLOW = "cashflow_projects"
ENGINE_MANUAL = "manual_asset"
ALL_ENGINES = (ENGINE_BALANCE, ENGINE_TRADED, ENGINE_CASHFLOW, ENGINE_MANUAL)
HISTORY_ENGINES = (ENGINE_BALANCE, ENGINE_TRADED, ENGINE_CASHFLOW)

BOARD_VISIBILITIES = tuple(AnalyticsBoard.Visibility.values)
WIDGET_TYPES = tuple(AnalyticsWidget.WidgetType.values)
LAYOUT_SPANS = tuple(AnalyticsWidget.LayoutSpan.values)
BENCHMARK_RETURN_TYPES = tuple(AnalyticsBenchmark.ReturnType.values)
BENCHMARK_CURRENCY_MODES = ("base", "native")

SERIES_METRICS = (
    "value",
    "invested",
    "pnl",
    "twr_index",
    "drawdown",
    "monthly_variation",
)
CHART_STYLES = ("line", "area", "bar", "stacked_bar", "donut", "horizontal_bar")
GROUPING_MODES = (
    "total",
    "position",
    "instrument",
    "account",
    "section",
    "asset_class",
    "currency",
    "provider",
)
TIME_RANGES = ("3m", "6m", "ytd", "1y", "2y", "5y", "all", "custom")
GRANULARITIES = ("auto", "month", "day")
TRAILING_CAGR_YEARS: dict[str, int] = {
    "cagr_1y": 1,
    "cagr_2y": 2,
    "cagr_3y": 3,
}


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    key: str
    unit: str  # "currency" | "percent" | "ratio" | "index"
    category: (
        str  # "valuation" | "performance" | "allocation" | "risk" | "consistency" | "cashflow"
    )
    compatible_engines: tuple[str, ...]
    requires_history: bool = False
    requires_benchmark: bool = False
    supports_breakdown: bool = False
    supports_table: bool = True
    supports_kpi: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "unit": self.unit,
            "category": self.category,
            "compatible_engines": list(self.compatible_engines),
            "requires_history": self.requires_history,
            "requires_benchmark": self.requires_benchmark,
            "supports_breakdown": self.supports_breakdown,
            "supports_table": self.supports_table,
            "supports_kpi": self.supports_kpi,
        }


@dataclass(frozen=True, slots=True)
class CuratedBenchmark:
    key: str
    name: str
    ticker: str
    currency: str
    return_type: str
    category: str

    @property
    def ref(self) -> str:
        return f"preset:{self.key}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "key": self.key,
            "name": self.name,
            "ticker": self.ticker,
            "currency": self.currency,
            "return_type": self.return_type,
            "category": self.category,
        }


CURATED_BENCHMARKS: tuple[CuratedBenchmark, ...] = (
    CuratedBenchmark(
        key="iwda",
        name="MSCI World Acc (IWDA)",
        ticker="IWDA.AS",
        currency="EUR",
        return_type=AnalyticsBenchmark.ReturnType.TOTAL_RETURN,
        category="etf_acc",
    ),
    CuratedBenchmark(
        key="vwce",
        name="FTSE All-World Acc (VWCE)",
        ticker="VWCE.DE",
        currency="EUR",
        return_type=AnalyticsBenchmark.ReturnType.TOTAL_RETURN,
        category="etf_acc",
    ),
    CuratedBenchmark(
        key="cspx",
        name="S&P 500 Acc (CSPX)",
        ticker="CSPX.L",
        currency="USD",
        return_type=AnalyticsBenchmark.ReturnType.TOTAL_RETURN,
        category="etf_acc",
    ),
    CuratedBenchmark(
        key="sp500",
        name="S&P 500 Index",
        ticker="^GSPC",
        currency="USD",
        return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
        category="equity_index",
    ),
    CuratedBenchmark(
        key="ndx",
        name="Nasdaq 100 Index",
        ticker="^NDX",
        currency="USD",
        return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
        category="equity_index",
    ),
    CuratedBenchmark(
        key="stoxx50",
        name="Euro Stoxx 50",
        ticker="^STOXX50E",
        currency="EUR",
        return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
        category="equity_index",
    ),
    CuratedBenchmark(
        key="ibex",
        name="IBEX 35",
        ticker="^IBEX",
        currency="EUR",
        return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
        category="equity_index",
    ),
    CuratedBenchmark(
        key="gold",
        name="Gold Futures",
        ticker="GC=F",
        currency="USD",
        return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
        category="commodity",
    ),
    CuratedBenchmark(
        key="btc",
        name="Bitcoin",
        ticker="BTC-USD",
        currency="USD",
        return_type=AnalyticsBenchmark.ReturnType.PRICE_RETURN,
        category="crypto",
    ),
)

CURATED_BENCHMARKS_BY_KEY = {item.key: item for item in CURATED_BENCHMARKS}


METRIC_DEFINITIONS: tuple[MetricDefinition, ...] = (
    MetricDefinition(
        key="current_value",
        unit="currency",
        category="valuation",
        compatible_engines=ALL_ENGINES,
        supports_breakdown=True,
    ),
    MetricDefinition(
        key="invested_capital",
        unit="currency",
        category="valuation",
        compatible_engines=HISTORY_ENGINES,
        supports_breakdown=True,
    ),
    MetricDefinition(
        key="unrealized_pnl",
        unit="currency",
        category="performance",
        compatible_engines=(ENGINE_TRADED,),
    ),
    MetricDefinition(
        key="realized_pnl",
        unit="currency",
        category="performance",
        compatible_engines=(ENGINE_TRADED,),
    ),
    MetricDefinition(
        key="total_pnl",
        unit="currency",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
    ),
    MetricDefinition(
        key="total_return_pct",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
    ),
    MetricDefinition(
        key="weight_in_scope",
        unit="percent",
        category="allocation",
        compatible_engines=ALL_ENGINES,
        supports_kpi=False,
    ),
    MetricDefinition(
        key="weight_in_net_worth",
        unit="percent",
        category="allocation",
        compatible_engines=ALL_ENGINES,
    ),
    MetricDefinition(
        key="net_contributions",
        unit="currency",
        category="cashflow",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="twr",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="cagr",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="cagr_1y",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="cagr_2y",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="cagr_3y",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="mwr_xirr",
        unit="percent",
        category="performance",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="max_drawdown",
        unit="percent",
        category="risk",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="current_drawdown",
        unit="percent",
        category="risk",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="annualized_volatility",
        unit="percent",
        category="risk",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="sharpe_simple",
        unit="ratio",
        category="risk",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="best_month",
        unit="percent",
        category="consistency",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="worst_month",
        unit="percent",
        category="consistency",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="positive_months_pct",
        unit="percent",
        category="consistency",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
    ),
    MetricDefinition(
        key="excess_return",
        unit="percent",
        category="benchmark",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
        requires_benchmark=True,
    ),
    MetricDefinition(
        key="beta",
        unit="ratio",
        category="benchmark",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
        requires_benchmark=True,
    ),
    MetricDefinition(
        key="correlation",
        unit="ratio",
        category="benchmark",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
        requires_benchmark=True,
    ),
    MetricDefinition(
        key="tracking_error",
        unit="percent",
        category="benchmark",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
        requires_benchmark=True,
    ),
    MetricDefinition(
        key="information_ratio",
        unit="ratio",
        category="benchmark",
        compatible_engines=HISTORY_ENGINES,
        requires_history=True,
        requires_benchmark=True,
    ),
)

METRIC_KEYS = tuple(item.key for item in METRIC_DEFINITIONS)
METRICS_BY_KEY = {item.key: item for item in METRIC_DEFINITIONS}

SERIES_METRIC_METADATA: tuple[dict[str, Any], ...] = (
    {"key": "value", "unit": "currency", "compatible_engines": list(HISTORY_ENGINES)},
    {"key": "invested", "unit": "currency", "compatible_engines": list(HISTORY_ENGINES)},
    {"key": "pnl", "unit": "currency", "compatible_engines": list(HISTORY_ENGINES)},
    {"key": "twr_index", "unit": "index", "compatible_engines": list(HISTORY_ENGINES)},
    {"key": "drawdown", "unit": "percent", "compatible_engines": list(HISTORY_ENGINES)},
    {"key": "monthly_variation", "unit": "currency", "compatible_engines": list(HISTORY_ENGINES)},
)


def default_presets() -> list[dict[str, Any]]:
    """Return built-in one-click widget presets."""
    return [
        {
            "key": "compare_base_100",
            "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
            "layout_span": AnalyticsWidget.LayoutSpan.FULL,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
                "scope": {"grouping": "instrument"},
                "series_metric": "twr_index",
                "chart_style": "line",
                "benchmarks": ["preset:iwda"],
                "benchmark_currency_mode": "base",
                "timeframe": {"range": "1y", "granularity": "auto"},
            },
        },
        {
            "key": "portfolio_vs_benchmark_pme",
            "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
            "layout_span": AnalyticsWidget.LayoutSpan.FULL,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
                "scope": {"grouping": "total"},
                "series_metric": "value",
                "compare_invested": True,
                "compare_benchmark_pme": True,
                "benchmarks": ["preset:iwda"],
                "benchmark_currency_mode": "base",
                "chart_style": "area",
                "timeframe": {"range": "1y", "granularity": "auto"},
            },
        },
        {
            "key": "value_vs_invested",
            "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
            "layout_span": AnalyticsWidget.LayoutSpan.FULL,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
                "scope": {"grouping": "total"},
                "series_metric": "value",
                "compare_invested": True,
                "chart_style": "area",
                "timeframe": {"range": "1y", "granularity": "auto"},
            },
        },
        {
            "key": "performance_risk_table",
            "widget_type": AnalyticsWidget.WidgetType.TABLE,
            "layout_span": AnalyticsWidget.LayoutSpan.FULL,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.TABLE,
                "scope": {"grouping": "instrument"},
                "metrics": [
                    "current_value",
                    "weight_in_scope",
                    "total_pnl",
                    "twr",
                    "mwr_xirr",
                    "cagr",
                    "max_drawdown",
                    "annualized_volatility",
                    "sharpe_simple",
                ],
                "sort_by": "current_value",
                "sort_dir": "desc",
                "timeframe": {"range": "1y", "granularity": "auto"},
            },
        },
        {
            "key": "drawdown_underwater",
            "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
            "layout_span": AnalyticsWidget.LayoutSpan.HALF,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.TIME_SERIES,
                "scope": {"grouping": "total"},
                "series_metric": "drawdown",
                "chart_style": "area",
                "timeframe": {"range": "2y", "granularity": "auto"},
            },
        },
        {
            "key": "allocation_breakdown",
            "widget_type": AnalyticsWidget.WidgetType.BREAKDOWN,
            "layout_span": AnalyticsWidget.LayoutSpan.HALF,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.BREAKDOWN,
                "scope": {"grouping": "asset_class"},
                "breakdown_metric": "current_value",
                "chart_style": "donut",
                "timeframe": {"range": "1y", "granularity": "auto"},
            },
        },
        {
            "key": "kpi_summary",
            "widget_type": AnalyticsWidget.WidgetType.KPI,
            "layout_span": AnalyticsWidget.LayoutSpan.FULL,
            "definition": {
                "widget_type": AnalyticsWidget.WidgetType.KPI,
                "scope": {"grouping": "total"},
                "metrics": [
                    "current_value",
                    "total_pnl",
                    "twr",
                    "mwr_xirr",
                    "max_drawdown",
                    "sharpe_simple",
                ],
                "timeframe": {"range": "1y", "granularity": "auto"},
            },
        },
    ]
