"""Monthly valuation traversal for traded sources."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from .funds import calculate_fund_positions
from .positions import PositionAccumulator
from .stocks import apply_splits

Record = Mapping[str, Any]


def _target_month(ordered_months: Sequence[str], iso_date: Any) -> str | None:
    """Map events in gaps to the next existing close, without adding months."""
    pos = bisect_left(ordered_months, str(iso_date or "")[:7])
    return ordered_months[pos] if pos < len(ordered_months) else None


def _fund_position_value(position: Record) -> float:
    marked = position.get("valor_actual")
    if marked is not None and marked != "":
        return float(marked)
    return float(position.get("total_invertido") or 0.0)


def _monthly_fund_values(
    ordered_months: Sequence[str],
    transaction_rows: Sequence[Record],
    prices_by_month: Mapping[str, Mapping[str, Decimal]],
    fund_map: Mapping[str, Mapping[str, Any]],
) -> list[float]:
    dated_rows = [
        (str((row.get("fecha_liquidacion") or row.get("fecha_operacion")) or "")[:7], row)
        for row in transaction_rows
    ]
    row_months = {
        target
        for eff_month, _row in dated_rows
        if (target := _target_month(ordered_months, eff_month)) is not None
    }
    prices_as_of: dict[str, Decimal] = {}
    rows_as_of: list[Record] = []
    last_value = 0.0
    values: list[float] = []

    for month in ordered_months:
        prices_changed = False
        for key, close_value in (prices_by_month.get(month) or {}).items():
            if prices_as_of.get(key) != close_value:
                prices_as_of[key] = close_value
                prices_changed = True

        rows_changed = month in row_months
        if rows_changed:
            # Settlement determines inclusion, but the original order determines sums.
            rows_as_of = [row for eff_month, row in dated_rows if eff_month <= month]

        if not rows_as_of:
            last_value = 0.0
        elif rows_changed or prices_changed:
            positions = calculate_fund_positions(rows_as_of, fund_map, prices_as_of)
            last_value = 0.0
            for position in positions:
                last_value += _fund_position_value(position)
        values.append(last_value)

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
        return _monthly_fund_values(
            ordered_months, transaction_rows, prices_by_month, fund_map or {}
        )
    if kind not in ("stock", "crypto"):
        raise ValueError(f"Unknown traded source: {kind}")
    return _monthly_position_values(
        ordered_months,
        transaction_rows,
        prices_by_month,
        asset_key="isin" if kind == "stock" else "symbol",
        split_rows=split_rows if kind == "stock" else (),
    )
