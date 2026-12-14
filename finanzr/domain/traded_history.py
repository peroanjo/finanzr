"""Monthly valuation traversal for traded sources."""

from __future__ import annotations

from bisect import insort
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from operator import itemgetter
from typing import Any

from .funds import calculate_fund_positions
from .positions import PositionAccumulator
from .stocks import apply_splits

Record = Mapping[str, Any]


def month_end_iso(month: str) -> str:
    """Return the inclusive ISO end date (YYYY-MM-DD) for a YYYY-MM month."""
    month_start = date.fromisoformat(f"{month}-01")
    if month_start.month == 12:
        month_end = date(month_start.year, 12, 31)
    else:
        month_end = date(month_start.year, month_start.month + 1, 1) - timedelta(days=1)
    return month_end.isoformat()


def _fund_effective_date(row: Record) -> str:
    return str((row.get("fecha_liquidacion") or row.get("fecha_operacion")) or "")[:10]


def _monthly_fund_values(
    ordered_months: Sequence[str],
    transaction_rows: Sequence[Record],
    prices_by_month: Mapping[str, Mapping[str, Decimal]],
    fund_map: Mapping[str, Mapping[str, Any]],
) -> list[float]:
    indexed_rows = sorted(
        ((idx, _fund_effective_date(row), row) for idx, row in enumerate(transaction_rows)),
        key=lambda item: (item[1], item[0]),
    )
    prices_as_of: dict[str, Decimal] = {}
    active_rows: list[tuple[int, Record]] = []
    rows_as_of: list[Record] = []
    row_index = 0
    last_index = -1
    last_value = 0.0
    values: list[float] = []

    for month in ordered_months:
        prices_changed = False
        month_prices = prices_by_month.get(month)
        if month_prices:
            for key, close_value in month_prices.items():
                if prices_as_of.get(key) != close_value:
                    prices_as_of[key] = close_value
                    prices_changed = True

        cutoff = month_end_iso(month)
        rows_changed = False
        needs_resort = False
        while row_index < len(indexed_rows) and indexed_rows[row_index][1] <= cutoff:
            orig_idx, _eff_date, row = indexed_rows[row_index]
            active_rows.append((orig_idx, row))
            rows_changed = True
            if orig_idx < last_index:
                needs_resort = True
            else:
                last_index = orig_idx
                rows_as_of.append(row)
            row_index += 1
        if needs_resort:
            active_rows.sort(key=itemgetter(0))
            rows_as_of = [row for _idx, row in active_rows]
            last_index = active_rows[-1][0]

        if not rows_as_of:
            last_value = 0.0
            values.append(0.0)
            continue

        if not rows_changed and not prices_changed:
            values.append(last_value)
            continue

        positions = calculate_fund_positions(rows_as_of, fund_map, prices_as_of)
        total = 0.0
        for position in positions:
            marked_value = position.get("valor_actual")
            if marked_value is not None and marked_value != "":
                total += float(marked_value)
            else:
                total += float(position.get("total_invertido") or 0.0)
        last_value = total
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
    ordered_rows = sorted(
        transaction_rows,
        key=lambda row: str(row.get("fecha_operacion") or ""),
    )
    splits_by_date = sorted(
        enumerate(split_rows),
        key=lambda pair: (str(pair[1].get("fecha") or "")[:10], pair[0]),
    )
    split_assets = {str(split.get(asset_key, "")) for _idx, split in splits_by_date}

    prices_as_of: dict[str, Decimal] = {}
    accumulators: dict[str, PositionAccumulator] = {}
    sorted_keys: list[str] = []
    orders_by_asset: dict[str, list[Record]] = {}
    active_splits_by_asset: dict[str, list[tuple[int, Record]]] = {}

    row_index = 0
    split_index = 0
    values: list[float] = []

    for month in ordered_months:
        month_prices = prices_by_month.get(month)
        if month_prices:
            prices_as_of.update(month_prices)

        cutoff = month_end_iso(month)
        dirty_assets: set[str] = set()
        while (
            split_index < len(splits_by_date)
            and str(splits_by_date[split_index][1].get("fecha") or "")[:10] <= cutoff
        ):
            orig_idx, split = splits_by_date[split_index]
            asset_id = str(split.get(asset_key, ""))
            active_splits_by_asset.setdefault(asset_id, []).append((orig_idx, split))
            dirty_assets.add(asset_id)
            split_index += 1

        while (
            row_index < len(ordered_rows)
            and str(ordered_rows[row_index].get("fecha_operacion") or "")[:10] <= cutoff
        ):
            order = ordered_rows[row_index]
            asset_id = str(order.get(asset_key, ""))
            if asset_id in split_assets:
                orders_by_asset.setdefault(asset_id, []).append(order)
            if asset_id not in dirty_assets:
                accumulator = accumulators.get(asset_id)
                if accumulator is None:
                    accumulator = PositionAccumulator()
                    accumulators[asset_id] = accumulator
                    insort(sorted_keys, asset_id)
                accumulator.apply(order)
            row_index += 1

        for asset_id in dirty_assets:
            asset_orders = orders_by_asset.get(asset_id)
            if not asset_orders:
                continue
            applicable_splits = [
                split for _idx, split in sorted(active_splits_by_asset[asset_id], key=itemgetter(0))
            ]
            adjusted_orders = apply_splits(asset_orders, applicable_splits)
            accumulator = PositionAccumulator()
            for adjusted_order in adjusted_orders:
                accumulator.apply(adjusted_order)
            if asset_id not in accumulators:
                insort(sorted_keys, asset_id)
            accumulators[asset_id] = accumulator

        total = 0.0
        for asset_id in sorted_keys:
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
            ordered_months,
            transaction_rows,
            prices_by_month,
            fund_map or {},
        )
    if kind == "stock":
        return _monthly_position_values(
            ordered_months,
            transaction_rows,
            prices_by_month,
            asset_key="isin",
            split_rows=split_rows,
        )
    return _monthly_position_values(
        ordered_months,
        transaction_rows,
        prices_by_month,
        asset_key="symbol",
    )
