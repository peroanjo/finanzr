"""Workspace currency exposure aggregation across savings and investments."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from apps.accounts.models import Account
from apps.api.analysis_queries import asset_analysis, section_traded_items
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.projection import number
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.api.report_fx import ReportFx
from apps.api.section_queries import (
    active_report_sections,
    latest_section_snapshots,
    section_accounts,
    section_projects,
)
from apps.api.sharing import unplaced_resources, visible_accounts_for_workspace
from apps.market_data.fx import CurrencyConversionError, normalize_currency, rate_to_base
from apps.market_data.models import Instrument
from apps.workspaces.models import Workspace
from apps.workspaces.section_templates import PatrimonyBucket, SectionEngine
from finanzr.domain.real_estate import live_capital
from finanzr.domain.stocks import calculate_stock_positions


def _canonical_exposure_currency(raw: object, fallback: str) -> str:
    try:
        normalized = normalize_currency(raw, default=fallback)
    except CurrencyConversionError:
        return fallback
    return "GBP" if normalized == "GBp" else normalized


def fx_exposure_report(current_workspace: Workspace) -> dict[str, Any]:
    """Compute portfolio value grouped by native currency in the workspace base currency."""
    base_currency = _canonical_exposure_currency(current_workspace.base_currency, "EUR")
    totals_by_currency: dict[str, float] = defaultdict(float)
    counts_by_currency: dict[str, int] = defaultdict(int)
    sources_by_currency: dict[str, dict[tuple[str, str], dict[str, Any]]] = defaultdict(dict)

    def add_item(
        currency: object,
        source: str,
        value: float,
        *,
        section_id: str = "",
        section_name: str = "",
    ) -> None:
        if value <= 0:
            return
        code = _canonical_exposure_currency(currency, base_currency)
        totals_by_currency[code] += value
        counts_by_currency[code] += 1
        entry = sources_by_currency[code].setdefault(
            (source, section_id), {"source": source, "value": 0.0, "count": 0}
        )
        if section_id:
            entry.update(section_id=section_id, section_name=section_name)
        entry["value"] += value
        entry["count"] += 1

    sections = active_report_sections(current_workspace)
    fx = ReportFx()
    source_by_kind = {"fund": "funds", "stock": "stocks", "etf": "stocks", "crypto": "crypto"}
    if sections is None:
        visible_accounts = visible_accounts_for_workspace(current_workspace)
        active_accounts = visible_accounts.filter(archived_at__isnull=True)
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
                    accounts=active_accounts,
                    fx=fx,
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

        balance_kinds = [Account.Kind.SAVINGS]
        # Legacy workspaces suppress manual investment balances when traded positions exist.
        if not has_traded_positions:
            balance_kinds.append(Account.Kind.MANUAL_INVESTMENT)
        balance_accounts = visible_accounts.filter(kind__in=balance_kinds)
        for snapshot, value in latest_section_snapshots(
            balance_accounts.values_list("pk", flat=True), fx
        ):
            account = snapshot.account
            source = "savings" if account.kind == Account.Kind.SAVINGS else "manual_investments"
            add_item(snapshot.currency or account.currency, source, float(value))
    else:
        section_by_id = {section.pk: section for section in sections}
        balance_sections = [s for s in sections if s.engine == SectionEngine.BALANCE_ACCOUNTS]
        positions = section_traded_items(current_workspace, sections, fx, skip_missing_fx=True)
        unplaced_balances = unplaced_resources(current_workspace, Account).filter(
            tracking_mode=Account.TrackingMode.BALANCE
        )
        if positions:
            unplaced_balances = unplaced_balances.exclude(kind=Account.Kind.MANUAL_INVESTMENT)
        accounts = {
            account.pk: account
            for account in section_accounts(
                current_workspace, balance_sections, unplaced=unplaced_balances
            )
        }
        for snapshot, value in latest_section_snapshots(accounts, fx):
            account = accounts[snapshot.account_id]
            section = (
                section_by_id[account.visible_section_id] if account.visible_section_id else None
            )
            liquid = (
                section.patrimony_bucket == PatrimonyBucket.LIQUID
                if section is not None
                else account.kind == Account.Kind.SAVINGS
            )
            add_item(
                snapshot.currency or account.currency,
                "savings" if liquid else "manual_investments",
                float(value),
                section_id=str(section.pk) if section is not None else "",
                section_name=section.name if section is not None else "",
            )
        for position in positions:
            add_item(
                position["currency"],
                source_by_kind[position["origen"]],
                position["valor"],
                section_id=position.get("section_id", ""),
                section_name=position.get("section_name", ""),
            )
        for section_id, project in section_projects(
            current_workspace, sections, include_unplaced=True
        ):
            add_item(
                project.get("currency") or base_currency,
                "crowdfunding",
                live_capital(project),
                section_id=str(section_id) if section_id is not None else "",
                section_name=section_by_id[section_id].name if section_id is not None else "",
            )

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

    if sections is None:
        for project in real_estate_records_for_workspace(current_workspace):
            add_item(
                project.get("currency") or base_currency, "crowdfunding", live_capital(project)
            )

    total_value = sum(totals_by_currency.values())
    foreign_value = sum(val for code, val in totals_by_currency.items() if code != base_currency)
    currencies = []
    for code, val in sorted(totals_by_currency.items(), key=lambda kv: (-kv[1], kv[0])):
        is_base = code == base_currency
        source_rows = sorted(
            (
                {
                    **row,
                    "value": round(row["value"], 2),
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
