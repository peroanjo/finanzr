"""Unit tests for pure quantitative analytics domain calculations."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from finanzr.domain.analytics import (
    TimedPoint,
    calculate_annualized_volatility,
    calculate_benchmark_pme_series,
    calculate_cagr,
    calculate_drawdown,
    calculate_monthly_return_stats,
    calculate_relative_metrics,
    calculate_sharpe_ratio,
    calculate_trailing_annualized_return,
    calculate_twr_series,
    calculate_xirr,
    summarize_series_metrics,
)


class AnalyticsDomainTests(unittest.TestCase):
    def test_twr_isolates_contributions_and_withdrawals(self) -> None:
        points = [
            TimedPoint(date(2025, 1, 1), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2025, 2, 1), Decimal("1100"), Decimal("0")),  # +10%
            TimedPoint(date(2025, 3, 1), Decimal("1600"), Decimal("500")),  # +500 deposit, 0% mkt
            TimedPoint(date(2025, 4, 1), Decimal("880"), Decimal("-800")),  # +5% mkt then -800 wd
        ]
        series = calculate_twr_series(points)
        self.assertEqual(len(series), 4)
        self.assertEqual(series[0].wealth_index, Decimal("100.0000"))
        self.assertEqual(series[1].wealth_index, Decimal("110.0000"))
        self.assertEqual(series[2].wealth_index, Decimal("110.0000"))
        self.assertEqual(series[3].wealth_index, Decimal("115.5000"))
        self.assertEqual(series[3].cumulative_return, Decimal("0.155000"))

        # Withdrawal should NOT produce any drawdown on the TWR curve.
        dd = calculate_drawdown(series)
        self.assertEqual(dd.max_drawdown, Decimal("0.000000"))
        self.assertEqual(dd.current_drawdown, Decimal("0.000000"))

    def test_drawdown_tracks_peak_trough_and_recovery(self) -> None:
        points = [
            TimedPoint(date(2025, 1, 1), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2025, 2, 1), Decimal("1200"), Decimal("0")),  # peak 120
            TimedPoint(date(2025, 3, 1), Decimal("900"), Decimal("0")),  # trough 90 -> -25%
            TimedPoint(date(2025, 4, 1), Decimal("1080"), Decimal("0")),  # -10% current
        ]
        series = calculate_twr_series(points)
        dd = calculate_drawdown(series)
        self.assertEqual(dd.max_drawdown, Decimal("-0.250000"))
        self.assertEqual(dd.current_drawdown, Decimal("-0.100000"))
        self.assertEqual(dd.peak_date, date(2025, 2, 1))
        self.assertEqual(dd.trough_date, date(2025, 3, 1))

    def test_xirr_matches_exact_one_year_compound_return(self) -> None:
        rate = calculate_xirr(
            [
                (date(2025, 1, 1), Decimal("-1000")),
                (date(2026, 1, 1), Decimal("1100")),
            ]
        )
        self.assertIsNotNone(rate)
        assert rate is not None
        self.assertAlmostEqual(float(rate), 0.10, places=4)

    def test_xirr_handles_mid_year_contribution(self) -> None:
        # 1000 invested for 1 year, +1000 invested halfway -> at 10% p.a.
        # exact value = 1000*(1.1) + 1000*(1.1**0.5) = 2148.808848
        rate = calculate_xirr(
            [
                (date(2025, 1, 1), Decimal("-1000")),
                (date(2025, 7, 2), Decimal("-1000")),
                (date(2026, 1, 1), Decimal("2148.81")),
            ]
        )
        self.assertIsNotNone(rate)
        assert rate is not None
        self.assertAlmostEqual(float(rate), 0.10, places=3)

    def test_xirr_returns_none_when_window_too_short_or_one_sided(self) -> None:
        self.assertIsNone(
            calculate_xirr(
                [
                    (date(2025, 1, 1), Decimal("-1000")),
                    (date(2025, 1, 10), Decimal("1050")),
                ]
            )
        )
        self.assertIsNone(
            calculate_xirr(
                [
                    (date(2025, 1, 1), Decimal("-1000")),
                    (date(2026, 1, 1), Decimal("-500")),
                ]
            )
        )

    def test_cagr_volatility_sharpe_and_monthly_stats(self) -> None:
        points = [
            TimedPoint(date(2025, 1, 31), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2025, 2, 28), Decimal("1050"), Decimal("0")),  # +5%
            TimedPoint(date(2025, 3, 31), Decimal("1029"), Decimal("0")),  # -2%
            TimedPoint(date(2025, 4, 30), Decimal("1070.16"), Decimal("0")),  # +4%
            TimedPoint(date(2025, 5, 31), Decimal("1102.26"), Decimal("0")),  # +3%
        ]
        summary = summarize_series_metrics(points, granularity="month")
        self.assertIsNotNone(summary.twr)
        self.assertIsNotNone(summary.cagr)
        self.assertIsNotNone(summary.mwr_xirr)
        self.assertIsNotNone(summary.annualized_volatility)
        self.assertIsNotNone(summary.sharpe_simple)
        self.assertEqual(summary.best_month, Decimal("0.050000"))
        self.assertEqual(summary.worst_month, Decimal("-0.020000"))
        self.assertEqual(summary.positive_months_pct, Decimal("0.750000"))
        self.assertEqual(summary.net_contributions, Decimal("1000"))

        cagr_check = calculate_cagr(
            Decimal("0.21"), date(2024, 1, 1), date(2026, 1, 1), min_days=30
        )
        self.assertIsNotNone(cagr_check)
        assert cagr_check is not None
        self.assertAlmostEqual(float(cagr_check), 0.10, places=3)

        vol = calculate_annualized_volatility(summary.twr_series, periods_per_year=12)
        self.assertIsNotNone(vol)
        assert vol is not None
        self.assertGreater(vol, Decimal("0"))
        self.assertIsNotNone(calculate_sharpe_ratio(summary.cagr, vol))

        monthly = calculate_monthly_return_stats(summary.twr_series)
        self.assertEqual(monthly.month_count, 4)

    def test_single_point_series_returns_none_for_history_metrics(self) -> None:
        summary = summarize_series_metrics(
            [TimedPoint(date(2025, 1, 1), Decimal("500"), Decimal("500"))],
            granularity="month",
        )
        self.assertIsNone(summary.twr)
        self.assertIsNone(summary.cagr)
        self.assertIsNone(summary.mwr_xirr)
        self.assertIsNone(summary.max_drawdown)
        self.assertIsNone(summary.annualized_volatility)
        self.assertIsNone(summary.sharpe_simple)

    def test_relative_metrics_against_scaled_benchmark(self) -> None:
        # Portfolio moves at 1.5x the benchmark's exact period returns -> beta ~ 1.5, corr ~ 1.0
        bench_points = [
            TimedPoint(date(2025, 1, 31), Decimal("100"), ZERO_DEC),
            TimedPoint(date(2025, 2, 28), Decimal("104"), ZERO_DEC),  # +4%
            TimedPoint(date(2025, 3, 31), Decimal("101.92"), ZERO_DEC),  # -2%
            TimedPoint(date(2025, 4, 30), Decimal("108.0352"), ZERO_DEC),  # +6%
            TimedPoint(date(2025, 5, 31), Decimal("110.1959"), ZERO_DEC),  # +2%
        ]
        port_points = [
            TimedPoint(date(2025, 1, 31), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2025, 2, 28), Decimal("1060"), ZERO_DEC),  # +6%
            TimedPoint(date(2025, 3, 31), Decimal("1028.20"), ZERO_DEC),  # -3%
            TimedPoint(date(2025, 4, 30), Decimal("1120.738"), ZERO_DEC),  # +9%
            TimedPoint(date(2025, 5, 31), Decimal("1154.3601"), ZERO_DEC),  # +3%
        ]
        p_twr = calculate_twr_series(port_points)
        b_twr = calculate_twr_series(bench_points)
        rel = calculate_relative_metrics(p_twr, b_twr, granularity="month")
        self.assertIsNotNone(rel.excess_return)
        self.assertIsNotNone(rel.beta)
        self.assertIsNotNone(rel.correlation)
        self.assertIsNotNone(rel.tracking_error)
        assert rel.excess_return is not None
        assert rel.beta is not None
        assert rel.correlation is not None
        self.assertGreater(rel.excess_return, Decimal("0.04"))
        self.assertAlmostEqual(float(rel.beta), 1.5, places=2)
        self.assertAlmostEqual(float(rel.correlation), 1.0, places=3)

    def test_benchmark_pme_matches_user_cash_flows(self) -> None:
        # 1000 at price 100 (10 units) + 500 at price 125 (+4 units = 14 units).
        # At final price 150 -> mirror = 2100, invested = 1500, pnl = 600.
        portfolio_pts = [
            TimedPoint(date(2025, 1, 1), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2025, 2, 1), Decimal("1600"), Decimal("500")),
            TimedPoint(date(2025, 3, 1), Decimal("1900"), Decimal("0")),
        ]
        bench_prices = [
            (date(2025, 1, 1), Decimal("100")),
            (date(2025, 2, 1), Decimal("125")),
            (date(2025, 3, 1), Decimal("150")),
        ]
        pme = calculate_benchmark_pme_series(portfolio_pts, bench_prices)
        self.assertEqual(len(pme), 3)
        self.assertEqual(pme[0].value, Decimal("1000.00"))
        self.assertEqual(pme[1].value, Decimal("1750.00"))
        self.assertEqual(pme[2].value, Decimal("2100.00"))
        self.assertEqual(pme[2].invested, Decimal("1500.00"))
        self.assertEqual(pme[2].pnl, Decimal("600.00"))

    def test_trailing_annualized_returns_strict_coverage(self) -> None:
        # 3-year series compounding at exactly +10%/year: 100 -> 110 -> 121 -> 133.1
        points = [
            TimedPoint(date(2023, 12, 30), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2024, 12, 30), Decimal("1100"), ZERO_DEC),
            TimedPoint(date(2025, 12, 30), Decimal("1210"), ZERO_DEC),
            TimedPoint(date(2026, 12, 30), Decimal("1331"), ZERO_DEC),
        ]
        twr = calculate_twr_series(points)
        r1 = calculate_trailing_annualized_return(
            twr, years=1, granularity="day", as_of=date(2026, 12, 30)
        )
        r2 = calculate_trailing_annualized_return(
            twr, years=2, granularity="day", as_of=date(2026, 12, 30)
        )
        r3 = calculate_trailing_annualized_return(
            twr, years=3, granularity="day", as_of=date(2026, 12, 30)
        )
        assert r1 is not None and r2 is not None and r3 is not None
        self.assertAlmostEqual(float(r1), 0.10, places=3)
        self.assertAlmostEqual(float(r2), 0.10, places=3)
        self.assertAlmostEqual(float(r3), 0.10, places=3)

        # Shorter 14-month position strictly returns None for 2Y and 3Y
        short_points = [
            TimedPoint(date(2025, 10, 15), Decimal("1000"), Decimal("1000")),
            TimedPoint(date(2025, 12, 30), Decimal("1050"), ZERO_DEC),
            TimedPoint(date(2026, 12, 30), Decimal("1155"), ZERO_DEC),
        ]
        short_twr = calculate_twr_series(short_points)
        short_1y = calculate_trailing_annualized_return(
            short_twr, years=1, granularity="day", as_of=date(2026, 12, 30)
        )
        short_2y = calculate_trailing_annualized_return(
            short_twr, years=2, granularity="day", as_of=date(2026, 12, 30)
        )
        short_3y = calculate_trailing_annualized_return(
            short_twr, years=3, granularity="day", as_of=date(2026, 12, 30)
        )
        assert short_1y is not None
        self.assertAlmostEqual(float(short_1y), 0.10, places=3)
        self.assertIsNone(short_2y)
        self.assertIsNone(short_3y)


ZERO_DEC = Decimal("0")


if __name__ == "__main__":
    unittest.main()
