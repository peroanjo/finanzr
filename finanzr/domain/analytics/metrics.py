"""Framework-independent return and risk calculations for custom analytics.

All monetary values, returns, and ratios are represented as ``Decimal``.
Transcendental operations (fractional exponents for XIRR/CAGR and square roots
for volatility) convert back to quantized ``Decimal`` values immediately so
downstream callers keep deterministic precision.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from finanzr.domain.money import ZERO

_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_RATE_QUANT = Decimal("0.000001")
_INDEX_QUANT = Decimal("0.0001")
_RATIO_QUANT = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class TimedPoint:
    """Valuation and external cash flow observed on a single date.

    ``cashflow`` uses investor-contribution sign: positive for money added into
    the asset/portfolio, negative for money withdrawn out of it.
    """

    date: date
    value: Decimal
    cashflow: Decimal = ZERO


@dataclass(frozen=True, slots=True)
class TwrPoint:
    """Single point on a chain-linked Time-Weighted Return (TWR) curve."""

    date: date
    wealth_index: Decimal
    cumulative_return: Decimal
    period_return: Decimal
    drawdown: Decimal
    active: bool


@dataclass(frozen=True, slots=True)
class DrawdownSummary:
    """Peak-to-trough drawdown statistics computed on a TWR curve."""

    max_drawdown: Decimal | None
    current_drawdown: Decimal | None
    peak_date: date | None
    trough_date: date | None


@dataclass(frozen=True, slots=True)
class MonthlyReturnStats:
    """Monthly return consistency metrics derived from a TWR curve."""

    best_month: Decimal | None
    worst_month: Decimal | None
    positive_months_pct: Decimal | None
    month_count: int


@dataclass(frozen=True, slots=True)
class RelativeMetricsSummary:
    """Relative return and risk statistics against a reference benchmark."""

    excess_return: Decimal | None
    beta: Decimal | None
    correlation: Decimal | None
    tracking_error: Decimal | None
    information_ratio: Decimal | None


@dataclass(frozen=True, slots=True)
class PmePoint:
    """Single point on a cash-flow-matched mirror benchmark (PME) curve."""

    date: date
    value: Decimal
    invested: Decimal
    pnl: Decimal


@dataclass(frozen=True, slots=True)
class SeriesMetricsSummary:
    """Aggregated return and risk statistics for a valuation/cashflow series."""

    twr: Decimal | None
    cagr: Decimal | None
    mwr_xirr: Decimal | None
    max_drawdown: Decimal | None
    current_drawdown: Decimal | None
    drawdown_peak_date: date | None
    drawdown_trough_date: date | None
    annualized_volatility: Decimal | None
    sharpe_simple: Decimal | None
    best_month: Decimal | None
    worst_month: Decimal | None
    positive_months_pct: Decimal | None
    net_contributions: Decimal
    twr_series: list[TwrPoint]


def _quantize(value: Decimal, step: Decimal) -> Decimal:
    return value.quantize(step, rounding=ROUND_HALF_UP)


def _float_to_decimal(value: float, step: Decimal) -> Decimal | None:
    if not math.isfinite(value):
        return None
    return _quantize(Decimal(str(value)), step)


def calculate_twr_series(points: Sequence[TimedPoint]) -> list[TwrPoint]:
    """Build a chain-linked Base-100 TWR curve from dated valuations and cash flows.

    Uses the end-of-period cash-flow convention:
    ``r_t = (V_t - CF_t - V_{t-1}) / V_{t-1}`` when ``V_{t-1} > 0``.
    When re-entering from zero value with a positive contribution ``CF_t > 0``,
    ``r_t = (V_t - CF_t) / CF_t`` captures intraday gain on entry.
    """
    if not points:
        return []

    ordered = sorted(points, key=lambda item: item.date)
    wealth = _HUNDRED
    peak = _HUNDRED
    result: list[TwrPoint] = []
    started = False
    prev_value = ZERO

    for item in ordered:
        value = item.value
        cashflow = item.cashflow

        if not started:
            if value <= ZERO and cashflow <= ZERO:
                prev_value = value
                continue
            started = True
            period_return = ZERO
            if cashflow > ZERO and value > ZERO:
                raw_entry = (value - cashflow) / cashflow
                if raw_entry > Decimal("-1"):
                    period_return = raw_entry
            wealth = wealth * (_ONE + period_return)
            if wealth > peak:
                peak = wealth
            drawdown = (wealth - peak) / peak if peak > ZERO else ZERO
            result.append(
                TwrPoint(
                    date=item.date,
                    wealth_index=_quantize(wealth, _INDEX_QUANT),
                    cumulative_return=_quantize((wealth / _HUNDRED) - _ONE, _RATE_QUANT),
                    period_return=_quantize(period_return, _RATE_QUANT),
                    drawdown=_quantize(drawdown, _RATE_QUANT),
                    active=False,
                )
            )
            prev_value = value
            continue

        active = False
        period_return = ZERO
        if prev_value > ZERO:
            period_return = (value - cashflow - prev_value) / prev_value
            if period_return < Decimal("-1"):
                period_return = Decimal("-1")
            active = True
        elif cashflow > ZERO and value > ZERO:
            period_return = (value - cashflow) / cashflow
            if period_return < Decimal("-1"):
                period_return = Decimal("-1")
            active = True

        wealth = wealth * (_ONE + period_return)
        if wealth < ZERO:
            wealth = ZERO
        if wealth > peak:
            peak = wealth
        drawdown = (wealth - peak) / peak if peak > ZERO else ZERO
        result.append(
            TwrPoint(
                date=item.date,
                wealth_index=_quantize(wealth, _INDEX_QUANT),
                cumulative_return=_quantize((wealth / _HUNDRED) - _ONE, _RATE_QUANT),
                period_return=_quantize(period_return, _RATE_QUANT),
                drawdown=_quantize(drawdown, _RATE_QUANT),
                active=active,
            )
        )
        prev_value = value

    return result


def calculate_cagr(
    twr: Decimal | None,
    start_date: date,
    end_date: date,
    *,
    min_days: int = 30,
) -> Decimal | None:
    """Annualize a cumulative TWR over ``start_date..end_date``."""
    if twr is None:
        return None
    days = (end_date - start_date).days
    if days < min_days:
        return None
    base = float(_ONE + twr)
    if base <= 0.0:
        return None
    try:
        annualized = (base ** (365.25 / days)) - 1.0
    except (OverflowError, ValueError):
        return None
    return _float_to_decimal(annualized, _RATE_QUANT)


def _subtract_years(anchor: date, years: int) -> date:
    """Shift ``anchor`` back by ``years`` calendar years (clamping Feb 29 -> Feb 28)."""
    target_year = anchor.year - years
    try:
        return anchor.replace(year=target_year)
    except ValueError:
        return date(target_year, 2, 28)


def calculate_trailing_annualized_return(
    twr_points: Sequence[TwrPoint],
    *,
    years: int,
    granularity: str = "day",
    as_of: date | None = None,
) -> Decimal | None:
    """Compute strict trailing N-year annualized TWR return ending at the latest curve point.

    Returns ``None`` when the curve does not strictly cover the full N-year window
    (allowing a small tolerance for market holidays or month-end snapshots).
    """
    if years <= 0 or len(twr_points) < 2:
        return None
    end_point = twr_points[-1]
    if end_point.wealth_index <= ZERO:
        return None
    ref_end = as_of if as_of is not None and as_of >= end_point.date else end_point.date
    target_start = _subtract_years(ref_end, years)
    tolerance_days = 31 if granularity == "month" else 10

    anchor: TwrPoint | None = None
    for point in twr_points[:-1]:
        if point.date <= target_start:
            anchor = point
        else:
            break
    if anchor is None:
        first = twr_points[0]
        if (first.date - target_start).days <= tolerance_days:
            anchor = first
        else:
            return None

    elapsed_days = (end_point.date - anchor.date).days
    min_required_days = int(years * 365) - tolerance_days
    if elapsed_days < min_required_days or anchor.wealth_index <= ZERO:
        return None

    trailing_twr = (end_point.wealth_index / anchor.wealth_index) - _ONE
    return calculate_cagr(
        trailing_twr,
        anchor.date,
        end_point.date,
        min_days=min_required_days,
    )


def _xnpv(rate: float, flows: Sequence[tuple[float, float]]) -> float:
    total = 0.0
    base = 1.0 + rate
    if base <= 0.0:
        return float("inf")
    for years, amount in flows:
        try:
            total += amount / (base**years)
        except (OverflowError, ZeroDivisionError):
            return float("inf") if amount >= 0 else float("-inf")
    return total


def calculate_xirr(
    cashflows: Sequence[tuple[date, Decimal]],
    *,
    min_days: int = 30,
) -> Decimal | None:
    """Compute annualized Money-Weighted Return (XIRR) from signed dated flows.

    Conventions: cash invested by the user is negative, withdrawals and ending
    valuation are positive. Aggregates flows on identical dates before solving.
    """
    if len(cashflows) < 2:
        return None

    aggregated: dict[date, Decimal] = {}
    for flow_date, amount in cashflows:
        if amount == ZERO:
            continue
        aggregated[flow_date] = aggregated.get(flow_date, ZERO) + amount

    ordered = sorted(
        ((flow_date, amount) for flow_date, amount in aggregated.items() if amount != ZERO),
        key=lambda item: item[0],
    )
    if len(ordered) < 2:
        return None

    has_positive = any(amount > ZERO for _, amount in ordered)
    has_negative = any(amount < ZERO for _, amount in ordered)
    if not (has_positive and has_negative):
        return None

    start = ordered[0][0]
    end = ordered[-1][0]
    if (end - start).days < min_days:
        return None

    flows = [((flow_date - start).days / 365.0, float(amount)) for flow_date, amount in ordered]

    # Probe an ordered grid to locate a sign-change bracket closest to 0%.
    probe_rates = [
        -0.999,
        -0.95,
        -0.8,
        -0.5,
        -0.25,
        -0.1,
        0.0,
        0.05,
        0.1,
        0.2,
        0.4,
        0.8,
        1.5,
        3.0,
        10.0,
        50.0,
        200.0,
        1000.0,
    ]
    bracket: tuple[float, float] | None = None
    best_distance = float("inf")
    prev_rate = probe_rates[0]
    prev_val = _xnpv(prev_rate, flows)
    if math.isfinite(prev_val) and abs(prev_val) < 1e-9:
        return _float_to_decimal(prev_rate, _RATE_QUANT)

    for rate in probe_rates[1:]:
        val = _xnpv(rate, flows)
        if not math.isfinite(val):
            prev_rate, prev_val = rate, val
            continue
        if abs(val) < 1e-9:
            return _float_to_decimal(rate, _RATE_QUANT)
        if math.isfinite(prev_val) and ((prev_val < 0.0 < val) or (val < 0.0 < prev_val)):
            midpoint = 0.5 * (prev_rate + rate)
            distance = abs(midpoint)
            if distance < best_distance:
                best_distance = distance
                bracket = (prev_rate, rate)
        prev_rate, prev_val = rate, val

    if bracket is None:
        return None

    low, high = bracket
    f_low = _xnpv(low, flows)
    for _ in range(100):
        mid = 0.5 * (low + high)
        f_mid = _xnpv(mid, flows)
        if not math.isfinite(f_mid):
            return None
        if abs(f_mid) < 1e-9 or abs(high - low) < 1e-10:
            return _float_to_decimal(mid, _RATE_QUANT)
        if (f_low < 0.0 < f_mid) or (f_mid < 0.0 < f_low):
            high = mid
        else:
            low = mid
            f_low = f_mid

    return _float_to_decimal(0.5 * (low + high), _RATE_QUANT)


def calculate_drawdown(twr_points: Sequence[TwrPoint]) -> DrawdownSummary:
    """Compute maximum and current drawdown on a TWR wealth curve."""
    if len(twr_points) < 2:
        return DrawdownSummary(None, None, None, None)

    running_peak = twr_points[0].wealth_index
    running_peak_date = twr_points[0].date
    max_dd = ZERO
    best_peak_date: date | None = None
    best_trough_date: date | None = None

    for point in twr_points:
        if point.wealth_index >= running_peak:
            running_peak = point.wealth_index
            running_peak_date = point.date
            continue
        if running_peak <= ZERO:
            continue
        dd = (point.wealth_index - running_peak) / running_peak
        if dd < max_dd:
            max_dd = dd
            best_peak_date = running_peak_date
            best_trough_date = point.date

    last = twr_points[-1]
    current_dd = (last.wealth_index - running_peak) / running_peak if running_peak > ZERO else ZERO
    return DrawdownSummary(
        max_drawdown=_quantize(max_dd, _RATE_QUANT),
        current_drawdown=_quantize(current_dd, _RATE_QUANT),
        peak_date=best_peak_date,
        trough_date=best_trough_date,
    )


def calculate_annualized_volatility(
    twr_points: Sequence[TwrPoint],
    *,
    periods_per_year: int,
) -> Decimal | None:
    """Compute annualized sample standard deviation of active TWR period returns."""
    if periods_per_year <= 0:
        return None
    returns = [float(point.period_return) for point in twr_points if point.active]
    if len(returns) < 2:
        return None
    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    if variance < 0.0:
        return None
    annualized = math.sqrt(variance) * math.sqrt(periods_per_year)
    return _float_to_decimal(annualized, _RATE_QUANT)


def calculate_sharpe_ratio(
    cagr: Decimal | None,
    volatility: Decimal | None,
    *,
    risk_free_rate: Decimal = ZERO,
) -> Decimal | None:
    """Compute simple annualized Sharpe ratio ``(CAGR - r_f) / volatility``."""
    if cagr is None or volatility is None or volatility <= ZERO:
        return None
    return _quantize((cagr - risk_free_rate) / volatility, _RATIO_QUANT)


def calculate_monthly_return_stats(twr_points: Sequence[TwrPoint]) -> MonthlyReturnStats:
    """Aggregate TWR wealth index by month-end and summarize monthly returns."""
    if len(twr_points) < 2:
        return MonthlyReturnStats(None, None, None, 0)

    month_ends: dict[str, Decimal] = {}
    for point in twr_points:
        month_key = point.date.isoformat()[:7]
        month_ends[month_key] = point.wealth_index

    ordered_months = [month_ends[key] for key in sorted(month_ends)]
    if len(ordered_months) < 2:
        return MonthlyReturnStats(None, None, None, 0)

    monthly_returns: list[Decimal] = []
    for previous, current in zip(ordered_months, ordered_months[1:], strict=False):
        if previous <= ZERO:
            continue
        monthly_returns.append(_quantize((current - previous) / previous, _RATE_QUANT))

    if not monthly_returns:
        return MonthlyReturnStats(None, None, None, 0)

    positive = sum(1 for item in monthly_returns if item > ZERO)
    positive_pct = _quantize(Decimal(positive) / Decimal(len(monthly_returns)), _RATE_QUANT)
    return MonthlyReturnStats(
        best_month=max(monthly_returns),
        worst_month=min(monthly_returns),
        positive_months_pct=positive_pct,
        month_count=len(monthly_returns),
    )


def summarize_series_metrics(
    points: Sequence[TimedPoint],
    *,
    granularity: str,
    risk_free_rate: Decimal = ZERO,
    min_annualize_days: int = 30,
) -> SeriesMetricsSummary:
    """Calculate the full return/risk summary for a valuation/cash-flow series."""
    ordered = sorted(points, key=lambda item: item.date)
    twr_series = calculate_twr_series(ordered)
    net_contributions = sum((item.cashflow for item in ordered), ZERO)

    if len(twr_series) < 2:
        return SeriesMetricsSummary(
            twr=None,
            cagr=None,
            mwr_xirr=None,
            max_drawdown=None,
            current_drawdown=None,
            drawdown_peak_date=None,
            drawdown_trough_date=None,
            annualized_volatility=None,
            sharpe_simple=None,
            best_month=None,
            worst_month=None,
            positive_months_pct=None,
            net_contributions=net_contributions,
            twr_series=twr_series,
        )

    start_date = twr_series[0].date
    end_date = twr_series[-1].date
    twr = twr_series[-1].cumulative_return
    cagr = calculate_cagr(twr, start_date, end_date, min_days=min_annualize_days)

    # Build MWR/XIRR cash flows: initial valuation is an investor outflow (-V_0),
    # subsequent contributions are outflows (-CF_t), withdrawals are inflows (+|CF_t|),
    # and ending valuation is a final inflow (+V_end).
    active_points = [item for item in ordered if item.date >= start_date]
    xirr_flows: list[tuple[date, Decimal]] = []
    if active_points:
        first = active_points[0]
        initial_outflow = first.cashflow if first.cashflow > ZERO else first.value
        if initial_outflow > ZERO:
            xirr_flows.append((first.date, -initial_outflow))
        for item in active_points[1:]:
            if item.cashflow != ZERO:
                xirr_flows.append((item.date, -item.cashflow))
        last = active_points[-1]
        if last.value > ZERO:
            xirr_flows.append((last.date, last.value))

    mwr_xirr = calculate_xirr(xirr_flows, min_days=min_annualize_days)
    drawdown = calculate_drawdown(twr_series)
    periods_per_year = 252 if granularity == "day" else 12
    volatility = calculate_annualized_volatility(twr_series, periods_per_year=periods_per_year)
    sharpe = calculate_sharpe_ratio(cagr, volatility, risk_free_rate=risk_free_rate)
    monthly = calculate_monthly_return_stats(twr_series)

    return SeriesMetricsSummary(
        twr=twr,
        cagr=cagr,
        mwr_xirr=mwr_xirr,
        max_drawdown=drawdown.max_drawdown,
        current_drawdown=drawdown.current_drawdown,
        drawdown_peak_date=drawdown.peak_date,
        drawdown_trough_date=drawdown.trough_date,
        annualized_volatility=volatility,
        sharpe_simple=sharpe,
        best_month=monthly.best_month,
        worst_month=monthly.worst_month,
        positive_months_pct=monthly.positive_months_pct,
        net_contributions=net_contributions,
        twr_series=twr_series,
    )


def _lookup_carry_forward(
    dates: Sequence[date],
    values: Sequence[Decimal],
    target: date,
) -> Decimal | None:
    idx = bisect_right(dates, target) - 1
    if idx < 0:
        return None
    return values[idx]


def calculate_relative_metrics(
    portfolio_twr: Sequence[TwrPoint],
    benchmark_twr: Sequence[TwrPoint],
    *,
    granularity: str,
    min_annualize_days: int = 30,
) -> RelativeMetricsSummary:
    """Compute excess return, beta, correlation, tracking error, and info ratio."""
    empty = RelativeMetricsSummary(None, None, None, None, None)
    if len(portfolio_twr) < 2 or len(benchmark_twr) < 2:
        return empty

    p_dates = [pt.date for pt in portfolio_twr]
    p_vals = [pt.wealth_index for pt in portfolio_twr]
    b_dates = [pt.date for pt in benchmark_twr]
    b_vals = [pt.wealth_index for pt in benchmark_twr]

    overlap_start = max(p_dates[0], b_dates[0])
    overlap_end = min(p_dates[-1], b_dates[-1])
    if overlap_start >= overlap_end:
        return empty

    # Use portfolio observation dates within the overlapping window so return
    # frequency matches the portfolio's active granularity.
    eval_dates = [d for d in p_dates if overlap_start <= d <= overlap_end]
    if len(eval_dates) < 2:
        return empty

    aligned: list[tuple[date, Decimal, Decimal]] = []
    for d in eval_dates:
        pw = _lookup_carry_forward(p_dates, p_vals, d)
        bw = _lookup_carry_forward(b_dates, b_vals, d)
        if pw is not None and bw is not None and pw > ZERO and bw > ZERO:
            aligned.append((d, pw, bw))

    if len(aligned) < 2:
        return empty

    twr_p = (aligned[-1][1] / aligned[0][1]) - _ONE
    twr_b = (aligned[-1][2] / aligned[0][2]) - _ONE
    excess_return = _quantize(twr_p - twr_b, _RATE_QUANT)

    p_rets: list[float] = []
    b_rets: list[float] = []
    for prev, curr in zip(aligned, aligned[1:], strict=False):
        p_rets.append(float((curr[1] - prev[1]) / prev[1]))
        b_rets.append(float((curr[2] - prev[2]) / prev[2]))

    if len(p_rets) < 2:
        return RelativeMetricsSummary(excess_return, None, None, None, None)

    diffs = [rp - rb for rp, rb in zip(p_rets, b_rets, strict=True)]
    mean_diff = sum(diffs) / len(diffs)
    var_diff = sum((x - mean_diff) ** 2 for x in diffs) / (len(diffs) - 1)
    periods_per_year = 252 if granularity == "day" else 12
    tracking_error = _float_to_decimal(
        math.sqrt(max(0.0, var_diff)) * math.sqrt(periods_per_year),
        _RATE_QUANT,
    )

    cagr_p = calculate_cagr(twr_p, aligned[0][0], aligned[-1][0], min_days=min_annualize_days)
    cagr_b = calculate_cagr(twr_b, aligned[0][0], aligned[-1][0], min_days=min_annualize_days)
    info_ratio: Decimal | None = None
    if (
        cagr_p is not None
        and cagr_b is not None
        and tracking_error is not None
        and tracking_error > ZERO
    ):
        info_ratio = _quantize((cagr_p - cagr_b) / tracking_error, _RATIO_QUANT)

    if len(p_rets) < 3:
        return RelativeMetricsSummary(excess_return, None, None, tracking_error, info_ratio)

    mean_p = sum(p_rets) / len(p_rets)
    mean_b = sum(b_rets) / len(b_rets)
    cov = sum((rp - mean_p) * (rb - mean_b) for rp, rb in zip(p_rets, b_rets, strict=True)) / (
        len(p_rets) - 1
    )
    var_p = sum((rp - mean_p) ** 2 for rp in p_rets) / (len(p_rets) - 1)
    var_b = sum((rb - mean_b) ** 2 for rb in b_rets) / (len(b_rets) - 1)

    beta: Decimal | None = None
    if var_b > 1e-18:
        beta = _float_to_decimal(cov / var_b, _RATIO_QUANT)

    correlation: Decimal | None = None
    if var_p > 1e-18 and var_b > 1e-18:
        corr_raw = max(-1.0, min(1.0, cov / math.sqrt(var_p * var_b)))
        correlation = _float_to_decimal(corr_raw, _RATIO_QUANT)

    return RelativeMetricsSummary(
        excess_return=excess_return,
        beta=beta,
        correlation=correlation,
        tracking_error=tracking_error,
        information_ratio=info_ratio,
    )


def calculate_benchmark_pme_series(
    portfolio_points: Sequence[TimedPoint],
    benchmark_prices: Sequence[tuple[date, Decimal]],
) -> list[PmePoint]:
    """Simulate a cash-flow-matched mirror benchmark (Public Market Equivalent).

    Applies the exact initial capital and subsequent external cash flows of the
    portfolio to a hypothetical holding in the benchmark index.
    """
    if not portfolio_points or not benchmark_prices:
        return []

    ordered_pts = sorted(portfolio_points, key=lambda item: item.date)
    ordered_prices = sorted(
        ((d, px) for d, px in benchmark_prices if px > ZERO),
        key=lambda item: item[0],
    )
    if not ordered_prices:
        return []

    b_dates = [d for d, _ in ordered_prices]
    b_vals = [px for _, px in ordered_prices]

    units = ZERO
    net_invested = ZERO
    started = False
    result: list[PmePoint] = []

    for pt in ordered_pts:
        px = _lookup_carry_forward(b_dates, b_vals, pt.date)
        if px is None:
            # Allow a small lead-in (up to 7 calendar days) for weekend/holiday start dates.
            if (b_dates[0] - pt.date).days <= 7:
                px = b_vals[0]
            else:
                continue

        if not started:
            initial_capital = pt.cashflow if pt.cashflow > ZERO else pt.value
            if initial_capital <= ZERO:
                continue
            started = True
            units = initial_capital / px
            net_invested = initial_capital
        elif pt.cashflow != ZERO:
            delta_units = pt.cashflow / px
            units = max(ZERO, units + delta_units)
            net_invested += pt.cashflow

        mirror_value = units * px
        result.append(
            PmePoint(
                date=pt.date,
                value=_quantize(mirror_value, Decimal("0.01")),
                invested=_quantize(net_invested, Decimal("0.01")),
                pnl=_quantize(mirror_value - net_invested, Decimal("0.01")),
            )
        )
    return result
