"""Workspace currency exposure aggregation across savings and investments."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from apps.accounts.models import Account, AccountSnapshot
from apps.api.analysis_queries import asset_analysis
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.projection import number
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.api.sharing import visible_accounts_for_workspace
from apps.market_data.fx import CurrencyConversionError, normalize_currency, rate_to_base
from apps.market_data.models import Instrument
from apps.workspaces.models import Workspace
from finanzr.domain.real_estate import live_capital
from finanzr.domain.stocks import calculate_stock_positions


def _canonical_exposure_currency(raw: object, fallback: str) -> str:
    try:
        normalized = normalize_currency(raw, default=fallback)
    except CurrencyConversionError:
        return fallback
    return "GBP" if normalized == "GBp" else normalized


def _latest_account_snapshots(
    current_workspace: Workspace, kind: str
) -> list[tuple[Account, AccountSnapshot]]:
    accounts = list(visible_accounts_for_workspace(current_workspace).filter(kind=kind))
    if not accounts:
        return []
    snapshots = (
        AccountSnapshot.objects.filter(account__in=accounts)
        .select_related("account")
        .order_by("account_id", "-date", "-created_at")
    )
    latest_by_account: dict[Any, AccountSnapshot] = {}
    for snap in snapshots:
        if snap.account_id not in latest_by_account:
            latest_by_account[snap.account_id] = snap
    return [
        (account, latest_by_account[account.id])
        for account in accounts
        if account.id in latest_by_account
    ]


def _snapshot_base_value(
    snapshot: AccountSnapshot,
    current_workspace: Workspace,
    base_currency: str,
) -> float:
    if snapshot.base_value is not None:
        return number(snapshot.base_value)
    raw_value = number(snapshot.value)
    snap_currency = _canonical_exposure_currency(
        snapshot.currency or snapshot.account.currency, base_currency
    )
    if snap_currency == base_currency or raw_value <= 0:
        return raw_value
    try:
        conversion = rate_to_base(
            snap_currency,
            base_currency,
            snapshot.date,
            persist=False,
            workspace=current_workspace,
        )
        return float(Decimal(str(raw_value)) * conversion.rate)
    except CurrencyConversionError:
        return raw_value


def fx_exposure_report(current_workspace: Workspace) -> dict[str, Any]:
    """Compute portfolio value grouped by native currency in the workspace base currency."""
    base_currency = _canonical_exposure_currency(current_workspace.base_currency, "EUR")
    totals_by_currency: dict[str, float] = defaultdict(float)
    counts_by_currency: dict[str, int] = defaultdict(int)
    sources_by_currency: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    def add_item(currency: object, source: str, value: float) -> None:
        if value <= 0:
            return
        code = _canonical_exposure_currency(currency, base_currency)
        totals_by_currency[code] += value
        counts_by_currency[code] += 1
        entry = sources_by_currency[code].setdefault(
            source, {"source": source, "value": 0.0, "count": 0}
        )
        entry["value"] += value
        entry["count"] += 1

    # 1. Savings accounts (always included)
    for account, snapshot in _latest_account_snapshots(current_workspace, Account.Kind.SAVINGS):
        val = _snapshot_base_value(snapshot, current_workspace, base_currency)
        add_item(snapshot.currency or account.currency, "savings", val)

    # 2. Traded investment positions (funds, stocks, crypto)
    has_traded_positions = False
    for kind, source_key in (
        (Instrument.Kind.FUND, "funds"),
        (Instrument.Kind.STOCK, "stocks"),
        (Instrument.Kind.CRYPTO, "crypto"),
    ):
        instruments_by_id = {
            str(inst.id): inst
            for inst in workspace_instruments_for_workspace(current_workspace, kind)
        }
        try:
            analysis = asset_analysis(
                current_workspace,
                kind,
                None,
                stock_calculator=calculate_stock_positions,
            )
        except CurrencyConversionError:
            continue
        positions = analysis["positions"] if isinstance(analysis, dict) else analysis
        for position in positions:
            val = number(position.get("current_value"))
            if val <= 0:
                continue
            has_traded_positions = True
            inst = instruments_by_id.get(str(position.get("instrument_id") or ""))
            native_currency = (
                (inst.quote_currency if inst and inst.quote_currency else None)
                or position.get("currency")
                or base_currency
            )
            add_item(native_currency, source_key, val)

    # 3. Manual investment balance accounts (only if no traded positions avoid double counting)
    if not has_traded_positions:
        for account, snapshot in _latest_account_snapshots(
            current_workspace, Account.Kind.MANUAL_INVESTMENT
        ):
            val = _snapshot_base_value(snapshot, current_workspace, base_currency)
            add_item(snapshot.currency or account.currency, "manual_investments", val)

    # 4. Manual portfolio assets
    for item in summary_manual_assets_for_workspace(current_workspace):
        raw_val = number(item.value)
        if raw_val <= 0:
            continue
        item_currency = _canonical_exposure_currency(item.currency, base_currency)
        val = raw_val
        if item_currency != base_currency:
            try:
                conv = rate_to_base(
                    item_currency,
                    base_currency,
                    item.valued_at or date.today(),
                    persist=False,
                    workspace=current_workspace,
                )
                val = float(Decimal(str(raw_val)) * conv.rate)
            except CurrencyConversionError:
                val = raw_val
        add_item(item_currency, "manual_assets", val)

    # 5. Real estate / Crowdfunding
    for project in real_estate_records_for_workspace(current_workspace):
        val = live_capital(project)
        if val <= 0:
            continue
        add_item(project.get("currency") or base_currency, "crowdfunding", val)

    total_value = sum(totals_by_currency.values())
    foreign_value = sum(
        val for code, val in totals_by_currency.items() if code != base_currency
    )
    currencies = []
    for code, val in sorted(totals_by_currency.items(), key=lambda kv: (-kv[1], kv[0])):
        is_base = code == base_currency
        source_rows = sorted(
            (
                {
                    "source": row["source"],
                    "value": round(row["value"], 2),
                    "count": row["count"],
                }
                for row in sources_by_currency[code].values()
            ),
            key=lambda row: (-row["value"], row["source"]),
        )
        currencies.append(
            {
                "currency": code,
                "value": round(val, 2),
                "share": round(val / total_value, 6) if total_value > 0 else 0.0,
                "is_base": is_base,
                "impact_5pct": 0.0 if is_base else round(val * 0.05, 2),
                "position_count": counts_by_currency[code],
                "sources": source_rows,
            }
        )

    return {
        "base_currency": base_currency,
        "total_value": round(total_value, 2),
        "foreign_value": round(foreign_value, 2),
        "foreign_share": round(foreign_value / total_value, 6) if total_value > 0 else 0.0,
        "currencies": currencies,
    }
