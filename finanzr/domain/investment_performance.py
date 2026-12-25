"""Shared historical performance calculations for traded investments.

The API deliberately supplies plain records and already converted market
histories.  Keeping the calculation here independent of Django makes the
transfer, split, saveback, and account-filter rules reusable and testable.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from .money import ZERO, decimal
from .positions import base_amount
from .savebacks import is_trade_republic_saveback

Record = Mapping[str, Any]

_FUND_BUYS = frozenset({"SUSCRIPCION", "SUSCR.POR TRASPASO I", "buy", "BUY"})
_FUND_SELLS = frozenset({"REEMBOLSO", "REEMB.POR TRASPASO I", "sell", "SELL"})
_FUND_TRANSFER_IN = "SUSCR.POR TRASPASO I"
_FUND_TRANSFER_OUT = "REEMB.POR TRASPASO I"
_TRADED_BUYS = frozenset({"Compra", "BUY", "buy", "Buy", "compra"})
_TRADED_SELLS = frozenset({"Venta", "SELL", "sell", "Sell", "venta"})
_EVENT_SPLIT = 0
_EVENT_TX = 1


def _text(value: Any) -> str:
    return str(value or "").strip()


def _record_date(record: Record) -> str:
    return _text(record.get("fecha_operacion") or record.get("trade_date"))[:10]


def _operation(record: Record) -> str:
    return _text(record.get("tipo_operacion") or record.get("operation_type"))


def _asset(record: Record, kind: str) -> str:
    key = "symbol" if kind == "crypto" else "isin"
    return _text(record.get(key) or record.get("asset_id"))


def _account(record: Record) -> str:
    return _text(record.get("cuenta_id") or record.get("account_id"))


def _quantity(record: Record) -> Decimal:
    return decimal(record.get("titulos") if "titulos" in record else record.get("quantity"))


def _amount(record: Record) -> Decimal:
    """Use the one stored net/base amount; fees must not be added twice."""
    return (
        base_amount(record)
        if "importe_neto" in record or "importe_base" in record
        else decimal(
            record.get("base_net_amount")
            if record.get("base_net_amount") not in (None, "")
            else record.get("net_amount")
        )
    )


def _is_saveback(record: Record) -> bool:
    return is_trade_republic_saveback(
        record.get("plataforma") or record.get("provider") or record.get("provider_label"),
        record.get("es_saveback") or record.get("is_saveback"),
    )


def _record_sort_key(record: Record) -> tuple[str, str]:
    """Sort same-day records by their stable public transaction UUID."""
    return _record_date(record), _text(record.get("id"))


def _normalise_splits(splits: Iterable[Record]) -> dict[str, list[tuple[str, Decimal]]]:
    grouped: dict[str, list[tuple[str, Decimal]]] = {}
    for split in splits:
        asset = _text(split.get("isin") or split.get("asset_id"))
        if not asset:
            continue
        split_date = _text(split.get("fecha") or split.get("effective_date"))[:10]
        if not split_date:
            continue
        try:
            ratio = decimal(split.get("ratio"))
            valid = ratio.is_finite() and ratio > ZERO
        except (ArithmeticError, ValueError):
            continue
        if valid:
            grouped.setdefault(asset, []).append((split_date, ratio))
    return grouped


@dataclass(slots=True)
class _AssetSweepState:
    price_series: list[tuple[str, Any]]
    events: list[tuple[str, int, int, Decimal]]
    price_idx: int = 0
    current_raw_price: Any = None
    current_price_decimal: Decimal | None = None
    event_idx: int = 0
    quantity: Decimal = ZERO


def _select_sorted_records(
    records: Iterable[Record],
    *,
    account_id: int | str | UUID = "all",
    timeline_end: str | None = None,
) -> list[Record]:
    selected_account = _text(account_id)
    selected = [
        record
        for record in records
        if (selected_account in {"", "all"} or _account(record) == selected_account)
        and (not timeline_end or _record_date(record) <= timeline_end)
    ]
    # Preserve source order only as a deterministic tie breaker for same-day
    # transactions.  The series itself is driven by available market dates.
    selected.sort(key=_record_sort_key)
    return selected


def active_performance_assets(
    records: Iterable[Record],
    *,
    kind: str = "fund",
    account_id: int | str | UUID = "all",
    splits: Iterable[Record] = (),
    timeline_start: str | None = None,
    timeline_end: str | None = None,
) -> set[str]:
    """Return assets that hold a positive position or transact during the window.

    Callers can use this to avoid fetching market histories for assets that were
    completely sold before ``timeline_start`` and never traded again inside the
    requested period.
    """
    if kind not in {"fund", "stock", "crypto"}:
        raise ValueError(f"Unsupported investment kind: {kind}")
    selected = _select_sorted_records(records, account_id=account_id, timeline_end=timeline_end)
    if not selected:
        return set()
    if not timeline_start:
        return {asset for record in selected if (asset := _asset(record, kind))}

    buys = _FUND_BUYS if kind == "fund" else _TRADED_BUYS
    sells = _FUND_SELLS if kind == "fund" else _TRADED_SELLS
    grouped_splits = _normalise_splits(splits) if kind == "stock" else {}

    active: set[str] = set()
    pre_window_events: dict[str, list[tuple[str, int, int, Decimal]]] = {}
    for index, record in enumerate(selected):
        asset = _asset(record, kind)
        if not asset:
            continue
        tx_date = _record_date(record)
        if tx_date >= timeline_start:
            active.add(asset)
            continue
        op = _operation(record)
        if op in buys:
            signed_qty = _quantity(record)
        elif op in sells:
            signed_qty = -_quantity(record)
        else:
            continue
        pre_window_events.setdefault(asset, []).append((tx_date, _EVENT_TX, index, signed_qty))

    for asset, events in pre_window_events.items():
        if asset in active:
            continue
        for split_idx, (split_date, ratio) in enumerate(grouped_splits.get(asset, ())):
            if split_date <= timeline_start:
                events.append((split_date, _EVENT_SPLIT, split_idx, ratio))
        events.sort(key=lambda item: (item[0], item[1], item[2]))
        quantity = ZERO
        for _event_date, event_kind, _order_idx, value in events:
            if event_kind == _EVENT_SPLIT:
                quantity *= value
            else:
                quantity += value
        if quantity > ZERO:
            active.add(asset)

    return active


def calculate_investment_performance(
    records: Iterable[Record],
    histories: Mapping[str, Mapping[str, Any]],
    *,
    kind: str = "fund",
    account_id: int | str | UUID = "all",
    splits: Iterable[Record] = (),
    ignore_savebacks: bool = False,
    timeline_start: str | None = None,
    timeline_end: str | None = None,
) -> list[dict[str, Any]]:
    """Return dated value/invested/P&L points for one investment kind.

    ``histories`` contains prices already converted into the workspace base
    currency.  Missing history for an instrument is intentionally ignored so
    one unavailable ticker cannot hide the rest of a portfolio.
    """
    if kind not in {"fund", "stock", "crypto"}:
        raise ValueError(f"Unsupported investment kind: {kind}")
    selected_account = _text(account_id)
    is_scoped_account = selected_account not in {"", "all"}
    selected = _select_sorted_records(records, account_id=account_id, timeline_end=timeline_end)

    buys = _FUND_BUYS if kind == "fund" else _TRADED_BUYS
    sells = _FUND_SELLS if kind == "fund" else _TRADED_SELLS
    # Fund transfer legs change holdings but are never external capital.
    external_buys = {"SUSCRIPCION", "buy", "BUY"} if kind == "fund" else _TRADED_BUYS
    external_sells = {"REEMBOLSO", "sell", "SELL"} if kind == "fund" else _TRADED_SELLS

    usable_assets: set[str] = set()
    for record in selected:
        asset = _asset(record, kind)
        if asset and asset in histories and histories[asset]:
            usable_assets.add(asset)
    if not usable_assets:
        return []

    sorted_assets = sorted(usable_assets)
    all_dates_set: set[str] = set()
    price_series_by_asset: dict[str, list[tuple[str, Any]]] = {}
    for asset in sorted_assets:
        normalized_prices: dict[str, Any] = {}
        for raw_date, raw_price in histories.get(asset, {}).items():
            day = _text(raw_date)[:10]
            if not day:
                continue
            if (not timeline_start or day >= timeline_start) and (
                not timeline_end or day <= timeline_end
            ):
                all_dates_set.add(day)
            if raw_price not in (None, ""):
                normalized_prices[day] = raw_price
        price_series_by_asset[asset] = sorted(normalized_prices.items())

    grouped_splits = _normalise_splits(splits) if kind == "stock" else {}
    asset_events: dict[str, list[tuple[str, int, int, Decimal]]] = {
        asset: [
            (split_date, _EVENT_SPLIT, split_idx, ratio)
            for split_idx, (split_date, ratio) in enumerate(grouped_splits.get(asset, ()))
        ]
        for asset in sorted_assets
    }

    # Flow events: (tx_date, ext_buy, ext_sell, transfer_in, transfer_out)
    flow_events: list[tuple[str, Decimal, Decimal, Decimal, Decimal]] = []
    for index, record in enumerate(selected):
        tx_date = _record_date(record)
        if (
            tx_date
            and (not timeline_start or tx_date >= timeline_start)
            and (not timeline_end or tx_date <= timeline_end)
        ):
            all_dates_set.add(tx_date)

        op = _operation(record)
        asset = _asset(record, kind)
        if asset in asset_events:
            if op in buys:
                asset_events[asset].append((tx_date, _EVENT_TX, index, _quantity(record)))
            elif op in sells:
                asset_events[asset].append((tx_date, _EVENT_TX, index, -_quantity(record)))

        ext_buy = ZERO
        ext_sell = ZERO
        tr_in = ZERO
        tr_out = ZERO
        if op in external_buys:
            ext_buy = (
                ZERO
                if (ignore_savebacks and kind == "stock" and _is_saveback(record))
                else _amount(record)
            )
        if op in external_sells:
            ext_sell = (
                ZERO
                if (ignore_savebacks and kind == "stock" and _is_saveback(record))
                else _amount(record)
            )
        if kind == "fund":
            if op == _FUND_TRANSFER_IN:
                tr_in = _amount(record)
            elif op == _FUND_TRANSFER_OUT:
                tr_out = _amount(record)
        if ext_buy or ext_sell or tr_in or tr_out:
            flow_events.append((tx_date, ext_buy, ext_sell, tr_in, tr_out))

    all_dates = sorted(all_dates_set)
    if not all_dates:
        return []

    asset_states: list[_AssetSweepState] = []
    for asset in sorted_assets:
        events = asset_events[asset]
        if events:
            events.sort(key=lambda item: (item[0], item[1], item[2]))
        asset_states.append(
            _AssetSweepState(
                price_series=price_series_by_asset[asset],
                events=events,
            )
        )

    is_fund_household = kind == "fund" and not is_scoped_account
    is_fund_scoped = kind == "fund" and is_scoped_account

    flow_idx = 0
    flow_count = len(flow_events)
    ext_contributions = ZERO
    ext_withdrawals = ZERO
    transfer_in_total = ZERO
    transfer_out_total = ZERO

    data: list[dict[str, Any]] = []
    for as_of in all_dates:
        while flow_idx < flow_count and flow_events[flow_idx][0] <= as_of:
            _tx_date, ext_buy, ext_sell, tr_in, tr_out = flow_events[flow_idx]
            if ext_buy:
                ext_contributions += ext_buy
            if ext_sell:
                ext_withdrawals += ext_sell
            if tr_in:
                transfer_in_total += tr_in
            if tr_out:
                transfer_out_total += tr_out
            flow_idx += 1

        # For the household series this bridges an unmatched transfer-out
        # until the corresponding transfer-in appears; account-scoped series
        # model each transfer as an account-level flow instead.
        total_value = (
            max(ZERO, transfer_out_total - transfer_in_total) if is_fund_household else ZERO
        )
        priced_asset = False

        for state in asset_states:
            prices = state.price_series
            p_idx = state.price_idx
            p_len = len(prices)
            while p_idx < p_len and prices[p_idx][0] <= as_of:
                state.current_raw_price = prices[p_idx][1]
                state.current_price_decimal = None
                p_idx += 1
            state.price_idx = p_idx
            if state.current_raw_price in (None, ""):
                continue
            priced_asset = True

            events = state.events
            e_idx = state.event_idx
            e_len = len(events)
            qty = state.quantity
            while e_idx < e_len and events[e_idx][0] <= as_of:
                _event_date, event_kind, _order_idx, value = events[e_idx]
                if event_kind == _EVENT_SPLIT:
                    qty *= value
                else:
                    qty += value
                e_idx += 1
            state.event_idx = e_idx
            state.quantity = qty
            if qty > ZERO:
                if state.current_price_decimal is None:
                    state.current_price_decimal = decimal(state.current_raw_price)
                total_value += qty * state.current_price_decimal

        contributions = (
            ext_contributions + transfer_in_total if is_fund_scoped else ext_contributions
        )
        withdrawals = ext_withdrawals + transfer_out_total if is_fund_scoped else ext_withdrawals
        # ``invertido`` remains net contributed capital for Funds-compatible
        # consumers; realized proceeds live in P&L rather than disappearing
        # when this net basis reaches zero.
        invested = max(ZERO, contributions - withdrawals)
        # Total P&L includes proceeds that have left the portfolio, so a full
        # liquidation retains its realized gain/loss instead of disappearing.
        pnl = total_value + withdrawals - contributions
        if not priced_asset or (
            total_value <= ZERO and contributions <= ZERO and withdrawals <= ZERO
        ):
            continue
        # Returns are measured against gross contributed capital.  Using the
        # net post-withdrawal balance would turn a profitable/losing full sale
        # into an undefined or ±100% return.
        percentage_basis = contributions
        pnl_pct = (pnl / percentage_basis * Decimal("100")) if percentage_basis > ZERO else ZERO
        data.append(
            {
                "fecha": as_of,
                "valor": round(float(total_value), 2),
                "invertido": round(float(invested), 2),
                "pnl": round(float(pnl), 2),
                "pnl_pct": round(float(pnl_pct), 3),
            }
        )
    return data
