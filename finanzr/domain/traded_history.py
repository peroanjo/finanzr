"""Monthly valuation traversal for traded sources."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Context, Decimal, DecimalException, getcontext
from operator import itemgetter
from typing import Any

from .funds import BUY_TYPES, SELL_TYPES, FundPositionAccumulator, legacy_fund_position
from .money import ZERO, decimal
from .positions import PositionAccumulator, base_amount
from .stocks import apply_splits

Record = Mapping[str, Any]
_BOUND_CONTEXT = Context(prec=64, rounding=ROUND_CEILING, traps=[])


def _target_month(ordered_months: Sequence[str], iso_date: Any) -> str | None:
    """Map events in gaps to the next existing close, without adding months."""
    pos = bisect_left(ordered_months, str(iso_date or "")[:7])
    return ordered_months[pos] if pos < len(ordered_months) else None


@dataclass(slots=True)
class _ExactSumBound:
    """Upper-bound significant digits needed by any ordering of a Decimal sum.

    Starting from ZERO (exponent 0), every partial sum P of finite terms t_i in
    any permutation satisfies |P| <= S = sum(|t_i|) and exp(P) >= E = min(0, min exp(t_i)).
    When S.adjusted() - E + 1 <= prec - 1 (within [Emin, Emax]), every partial sum is
    exact in the ambient context, so coefficient and exponent are order-independent.
    """

    abs_sum: Decimal = ZERO
    min_exp: int = 0

    def include(self, term: Decimal, prec: int, emin: int, emax: int) -> bool:
        if not term.is_finite():
            return False
        exp = term.as_tuple().exponent
        if not isinstance(exp, int):
            return False
        if exp < self.min_exp:
            self.min_exp = exp
        self.abs_sum = _BOUND_CONTEXT.add(self.abs_sum, term.copy_abs())
        if not self.abs_sum.is_finite():
            return False
        adjusted = self.abs_sum.adjusted()
        if self.min_exp < emin or adjusted > emax:
            return False
        return adjusted - self.min_exp + 1 <= prec - 1


@dataclass(slots=True)
class _FundExactnessBound:
    """Track order-independence exactness across the three fund totals for one ISIN."""

    exact: bool = True
    bought: _ExactSumBound = field(default_factory=_ExactSumBound)
    sold: _ExactSumBound = field(default_factory=_ExactSumBound)
    invested: _ExactSumBound = field(default_factory=_ExactSumBound)

    def include_order(self, order: Record, prec: int, emin: int, emax: int) -> bool:
        if not self.exact:
            return False
        operation = order.get("tipo_operacion")
        if operation not in BUY_TYPES and operation not in SELL_TYPES:
            return True
        ctx = getcontext()
        saved_flags = ctx.flags.copy()
        try:
            if operation in BUY_TYPES:
                quantity = decimal(order.get("titulos"))
                amount = base_amount(order)
                if not (
                    self.bought.include(quantity, prec, emin, emax)
                    and self.invested.include(amount, prec, emin, emax)
                ):
                    self.exact = False
            else:
                if not self.sold.include(decimal(order.get("titulos")), prec, emin, emax):
                    self.exact = False
        except DecimalException:
            self.exact = False
        finally:
            ctx.flags.update(saved_flags)
        return self.exact


def _legacy_history_value(
    active_rows: list[tuple[int, Record]],
    isin: str,
    raw_price: Any,
) -> float | None:
    active_rows.sort(key=itemgetter(0))
    position = legacy_fund_position(
        [order for _idx, order in active_rows],
        isin=isin,
        fund={},
        raw_price=raw_price,
    )
    if position is None:
        return None
    marked = position.get("valor_actual")
    if marked is not None and marked != "":
        return float(marked)
    return float(position.get("total_invertido") or 0.0)


def _monthly_fund_values(
    ordered_months: Sequence[str],
    transaction_rows: Sequence[Record],
    prices_by_month: Mapping[str, Mapping[str, Decimal]],
) -> list[float]:
    rows_by_month: dict[str, dict[str, list[tuple[int, Record]]]] = {}
    for idx, row in enumerate(transaction_rows):
        eff_month = str((row.get("fecha_liquidacion") or row.get("fecha_operacion")) or "")[:7]
        if (target := _target_month(ordered_months, eff_month)) is None:
            continue
        isin = str(row.get("isin", ""))
        month_bucket = rows_by_month.setdefault(target, {})
        month_bucket.setdefault(isin, []).append((idx, row))

    ctx = getcontext()
    prec, emin, emax = ctx.prec, ctx.Emin, ctx.Emax

    prices_as_of: dict[str, Decimal] = {}
    accumulators: dict[str, FundPositionAccumulator] = {}
    active_rows_by_isin: dict[str, list[tuple[int, Record]]] = {}
    min_index_by_isin: dict[str, int] = {}
    bounds: dict[str, _FundExactnessBound] = {}
    ordered_isins: list[str] = []
    cached_values: dict[str, float | None] = {}
    values: list[float] = []

    for month in ordered_months:
        dirty_isins: set[str] = set()
        if month_prices := prices_by_month.get(month):
            for key, close_value in month_prices.items():
                if prices_as_of.get(key) != close_value:
                    prices_as_of[key] = close_value
                    if key in active_rows_by_isin:
                        dirty_isins.add(key)

        order_dirty = False
        month_rows = rows_by_month.pop(month, None)
        if month_rows:
            for isin, new_rows in month_rows.items():
                new_min_idx = new_rows[0][0]
                existing_rows = active_rows_by_isin.get(isin)
                if existing_rows is None:
                    active_rows_by_isin[isin] = list(new_rows)
                    min_index_by_isin[isin] = new_min_idx
                    if ordered_isins and new_min_idx < min_index_by_isin[ordered_isins[-1]]:
                        order_dirty = True
                    ordered_isins.append(isin)
                    bounds[isin] = _FundExactnessBound()
                else:
                    existing_rows.extend(new_rows)
                    if new_min_idx < min_index_by_isin[isin]:
                        min_index_by_isin[isin] = new_min_idx
                        order_dirty = True
                dirty_isins.add(isin)

        if order_dirty:
            ordered_isins.sort(key=min_index_by_isin.__getitem__)

        for isin in ordered_isins:
            if isin not in dirty_isins:
                continue
            isin_flags = ctx.flags.copy()
            isin_new_rows = month_rows.get(isin) if month_rows else None
            bound = bounds[isin]
            if isin_new_rows:
                if bound.exact:
                    for _idx, order in isin_new_rows:
                        if not bound.include_order(order, prec, emin, emax):
                            break
                try:
                    if bound.exact:
                        accumulator = accumulators.get(isin)
                        if accumulator is None:
                            accumulator = FundPositionAccumulator()
                            accumulators[isin] = accumulator
                        for _idx, order in isin_new_rows:
                            accumulator.apply(order)
                    else:
                        active_rows = active_rows_by_isin[isin]
                        active_rows.sort(key=itemgetter(0))
                        accumulator = FundPositionAccumulator()
                        for _idx, order in active_rows:
                            accumulator.apply(order)
                        accumulators[isin] = accumulator
                    value = accumulator.history_value(prices_as_of.get(isin))
                    if value is None and ctx.flags != isin_flags:
                        raise DecimalException
                    cached_values[isin] = value
                except DecimalException:
                    ctx.flags.update(isin_flags)
                    bound.exact = False
                    accumulators.pop(isin, None)
                    cached_values[isin] = _legacy_history_value(
                        active_rows_by_isin[isin], isin, prices_as_of.get(isin)
                    )
            else:
                accumulator = accumulators.get(isin)
                if accumulator is not None:
                    cached_values[isin] = accumulator.history_value(prices_as_of.get(isin))
                else:
                    cached_values[isin] = _legacy_history_value(
                        active_rows_by_isin[isin], isin, prices_as_of.get(isin)
                    )

        # Sequential float addition matches calculate_fund_positions ordering.
        total = 0.0
        for isin in ordered_isins:
            value = cached_values[isin]
            if value is not None:
                total += value
        values.append(total)

    return values


def _monthly_position_values(
    ordered_months: Sequence[str],
    transaction_rows: Sequence[Record],
    prices_by_month: Mapping[str, Mapping[str, Decimal]],
    *,
    asset_key: str,
    split_rows: Sequence[Record] = (),
) -> list[float]:
    rows_by_month: dict[str, list[Record]] = {}
    for row in sorted(transaction_rows, key=lambda item: str(item.get("fecha_operacion") or "")):
        if (target := _target_month(ordered_months, row.get("fecha_operacion"))) is not None:
            rows_by_month.setdefault(target, []).append(row)

    splits_by_asset: dict[str, list[tuple[str, Record]]] = {}
    split_assets_by_month: dict[str, set[str]] = {}
    for split in split_rows:
        if (target := _target_month(ordered_months, split.get("fecha"))) is None:
            continue
        asset_id = str(split.get(asset_key, ""))
        splits_by_asset.setdefault(asset_id, []).append((target, split))
        split_assets_by_month.setdefault(target, set()).add(asset_id)

    prices_as_of: dict[str, Decimal] = {}
    accumulators: dict[str, PositionAccumulator] = defaultdict(PositionAccumulator)
    orders_by_asset: dict[str, list[Record]] = {}
    values: list[float] = []

    for month in ordered_months:
        if month_prices := prices_by_month.get(month):
            prices_as_of.update(month_prices)

        dirty_assets = split_assets_by_month.get(month) or ()
        for order in rows_by_month.get(month, ()):
            asset_id = str(order.get(asset_key, ""))
            if asset_id in splits_by_asset:
                orders_by_asset.setdefault(asset_id, []).append(order)
            if asset_id not in dirty_assets:
                accumulators[asset_id].apply(order)

        for asset_id in dirty_assets:
            if not (asset_orders := orders_by_asset.get(asset_id)):
                continue
            # Replay original trades in the original split order to preserve rounding.
            applicable_splits = [
                split for split_month, split in splits_by_asset[asset_id] if split_month <= month
            ]
            accumulator = PositionAccumulator()
            for adjusted_order in apply_splits(asset_orders, applicable_splits):
                accumulator.apply(adjusted_order)
            accumulators[asset_id] = accumulator

        # Sequential addition matches the original values at half-cent boundaries.
        total = 0.0
        for asset_id in sorted(accumulators):
            total += accumulators[asset_id].value_or_cost(prices_as_of.get(asset_id))
        values.append(total)

    return values


def monthly_traded_values(
    *,
    kind: str,
    ordered_months: Sequence[str],
    transaction_rows: Sequence[Record],
    prices_by_month: Mapping[str, Mapping[str, Decimal]],
    fund_map: Mapping[str, Mapping[str, Any]] | None = None,
    split_rows: Sequence[Record] = (),
) -> list[float]:
    """Compute monthly portfolio valuation for a single traded source."""
    if kind == "fund":
        return _monthly_fund_values(ordered_months, transaction_rows, prices_by_month)
    if kind not in ("stock", "crypto"):
        raise ValueError(f"Unknown traded source: {kind}")
    return _monthly_position_values(
        ordered_months,
        transaction_rows,
        prices_by_month,
        asset_key="isin" if kind == "stock" else "symbol",
        split_rows=split_rows if kind == "stock" else (),
    )
