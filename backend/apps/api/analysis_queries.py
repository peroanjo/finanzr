from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from apps.accounts.models import Account
from apps.api.account_queries import kind_accounts_for_workspace
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    instrument_calculation_row,
    stock_split_calculation_rows,
)
from apps.api.market_queries import calculation_price_rows_for_workspace
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.position_projection import native_position_rows
from apps.api.projection import number, provider_name
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.api.sharing import visible_market_rows_for_workspace
from apps.api.transaction_queries import transaction_calculation_rows_for_workspace
from apps.market_data.fx import normalize_currency
from apps.market_data.models import (
    Instrument,
    StockSplit,
)
from apps.workspaces.models import Workspace
from finanzr.domain.crypto import calculate_crypto_positions
from finanzr.domain.funds import calculate_fund_positions, calculate_fund_realized_pnl
from finanzr.domain.real_estate import live_capital
from finanzr.domain.savebacks import is_trade_republic_saveback
from finanzr.domain.stocks import calculate_stock_positions

StockPositionCalculator = Callable[
    [list[dict[str, Any]], dict[str, Any], list[StockSplitCalculationRow]],
    list[dict[str, Any]],
]


@dataclass(frozen=True, slots=True)
class _PreparedAnalysisMarketData:
    price_map: dict[str, Any]
    splits: list[StockSplitCalculationRow] = field(default_factory=list)
    fund_map: dict[str, dict[str, Any]] = field(default_factory=dict)


def _prepare_analysis_market_data(
    current_workspace: Workspace, kind: str
) -> _PreparedAnalysisMarketData:
    prices = calculation_price_rows_for_workspace(current_workspace, kind)
    key = "symbol" if kind == "crypto" else "isin"
    price_map = {row[key]: row["precio"] for row in prices}
    if kind == "stock":
        splits = stock_split_calculation_rows(
            visible_market_rows_for_workspace(current_workspace, StockSplit)
            .select_related("instrument")
            .prefetch_related("instrument__identifiers")
        )
        return _PreparedAnalysisMarketData(price_map=price_map, splits=splits)
    if kind == "crypto":
        return _PreparedAnalysisMarketData(price_map=price_map)
    fund_map: dict[str, dict[str, Any]] = {}
    for item in workspace_instruments_for_workspace(current_workspace, Instrument.Kind.FUND):
        fund_row = instrument_calculation_row(item)
        fund_map[fund_row["isin"]] = fund_row
    return _PreparedAnalysisMarketData(price_map=price_map, fund_map=fund_map)


def _group_rows_by_account(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row["cuenta_id"]), []).append(row)
    return grouped


def _analyzed_positions(
    kind: str,
    rows: list[dict[str, Any]],
    prepared: _PreparedAnalysisMarketData,
    *,
    account: Account | None,
    ignore_savebacks: bool,
    stock_calculator: StockPositionCalculator,
) -> list[dict[str, Any]]:
    if kind == "stock":
        if ignore_savebacks:
            rows = [
                {
                    **row,
                    "importe_neto": 0,
                    "importe_base": 0,
                }
                if is_trade_republic_saveback(row.get("plataforma"), row.get("es_saveback"))
                else row
                for row in rows
            ]
        return stock_calculator(rows, prepared.price_map, prepared.splits)
    if kind == "crypto":
        return calculate_crypto_positions(rows, prepared.price_map)
    return calculate_fund_positions(
        rows,
        prepared.fund_map,
        prepared.price_map,
        account_id=account.id if account is not None else None,
    )


def asset_analysis(
    current_workspace: Workspace,
    kind: str,
    selected_account: Account | None = None,
    *,
    ignore_savebacks: bool = False,
    stock_calculator: StockPositionCalculator = calculate_stock_positions,
) -> dict[str, Any] | list[dict[str, Any]]:
    rows = transaction_calculation_rows_for_workspace(current_workspace, kind, selected_account)
    positions = _analyzed_positions(
        kind,
        rows,
        _prepare_analysis_market_data(current_workspace, kind),
        account=selected_account,
        ignore_savebacks=ignore_savebacks,
        stock_calculator=stock_calculator,
    )
    base_currency = normalize_currency(current_workspace.base_currency)
    instruments = workspace_instruments_for_workspace(current_workspace, kind)
    native_positions = native_position_rows(
        positions,
        instruments,
        kind=kind,
        base_currency=base_currency,
    )
    if kind == Instrument.Kind.FUND:
        return {
            "positions": native_positions,
            "realized_pnl": float(calculate_fund_realized_pnl(rows)),
            "base_currency": base_currency,
        }
    return native_positions


def _other_portfolio_items(current_workspace: Workspace) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    properties = real_estate_records_for_workspace(current_workspace)
    manual_assets = summary_manual_assets_for_workspace(current_workspace)
    for item in manual_assets:
        value = number(item.value)
        if value <= 0:
            continue
        platform = provider_name(item)
        result.append(
            {
                "id": f"manual:{item.pk}",
                "nombre": item.name,
                "identificador": "",
                "clase": item.asset_class or "Otros",
                "subtipo": item.subtype or "Posición manual",
                "cuenta": platform or "Posiciones manuales",
                "cuenta_id": f"manual:{item.pk}",
                "plataforma": platform or "Manual",
                "valor": value,
                "origen": "manual",
            }
        )

    for project in properties:
        value = live_capital(project)
        if value <= 0:
            continue
        platform = str(project.get("platform") or "Inmobiliario")
        result.append(
            {
                "id": f"real-estate:{project['id']}",
                "nombre": project["name"],
                "identificador": "",
                "clase": "Inmobiliario",
                "subtipo": "Proyecto inmobiliario",
                "cuenta": platform,
                "cuenta_id": f"real-estate:{platform}",
                "plataforma": platform,
                "valor": value,
                "origen": "real_estate",
            }
        )

    return result


def _traded_portfolio_items(
    current_workspace: Workspace,
    *,
    ignore_savebacks: bool,
    stock_calculator: StockPositionCalculator,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    account_kinds = {
        "fund": Account.Kind.FUNDS,
        "stock": Account.Kind.STOCKS,
        "crypto": Account.Kind.CRYPTO,
    }
    default_classes = {
        "fund": "Fondos",
        "stock": "Acciones y ETF",
        "crypto": "Crypto",
    }
    default_subtypes = {
        "fund": "Fondo de inversión",
        "stock": "Acción o ETF",
        "crypto": "Criptomoneda",
    }
    for kind, account_kind in account_kinds.items():
        accounts = list(
            kind_accounts_for_workspace(current_workspace, account_kind).select_related("provider")
        )
        if not accounts:
            continue
        rows_by_account = _group_rows_by_account(
            transaction_calculation_rows_for_workspace(current_workspace, kind)
        )
        eligible_accounts: list[tuple[Account, str, list[dict[str, Any]]]] = []
        for account in accounts:
            account_uuid = str(account.id)
            account_rows = rows_by_account.get(account_uuid)
            if account_rows:
                eligible_accounts.append((account, account_uuid, account_rows))
        if not eligible_accounts:
            continue
        market_data = _prepare_analysis_market_data(current_workspace, kind)
        identity_key = "symbol" if kind == "crypto" else "isin"
        for account, account_uuid, account_rows in eligible_accounts:
            positions = _analyzed_positions(
                kind,
                account_rows,
                market_data,
                account=account if kind == "fund" else None,
                ignore_savebacks=ignore_savebacks,
                stock_calculator=stock_calculator,
            )
            for position in positions:
                value = number(position.get("valor_actual"))
                if value <= 0:
                    continue
                result.append(
                    {
                        "id": f"{kind}:{account_uuid}:{position[identity_key]}",
                        "nombre": position.get("nombre") or position[identity_key],
                        "identificador": position[identity_key],
                        "clase": position.get("tipo") or default_classes[kind],
                        "subtipo": position.get("subtipo") or default_subtypes[kind],
                        "cuenta": account.name,
                        "cuenta_id": f"{kind}:{account_uuid}",
                        "plataforma": provider_name(account),
                        "valor": value,
                        "origen": kind,
                    }
                )

    return result


def portfolio_report(
    current_workspace: Workspace,
    *,
    ignore_savebacks: bool = False,
    stock_calculator: StockPositionCalculator = calculate_stock_positions,
) -> dict[str, Any]:
    result = _other_portfolio_items(current_workspace)
    result.extend(
        _traded_portfolio_items(
            current_workspace, ignore_savebacks=ignore_savebacks, stock_calculator=stock_calculator
        )
    )
    result.sort(key=lambda item: (-item["valor"], item["nombre"]))
    total = sum(item["valor"] for item in result)
    return {
        "total": round(total, 2),
        "items": [
            {
                **item,
                "peso": round(item["valor"] / total, 8) if total else 0,
            }
            for item in result
        ],
    }
