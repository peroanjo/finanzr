from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from django.db.models import QuerySet

from apps.accounts.models import Account
from apps.api.account_queries import kind_accounts_for_workspace
from apps.api.instrument_queries import workspace_instruments_for_workspace
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    instrument_calculation_row,
    price_calculation_row,
    stock_split_calculation_rows,
)
from apps.api.market_queries import (
    calculation_price_rows_for_workspace,
    market_price_scopes,
    selected_prices_in_scopes,
)
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.position_projection import native_position_rows
from apps.api.projection import identifier, number, provider_name
from apps.api.real_estate_queries import real_estate_records_for_workspace
from apps.api.report_fx import ReportFx
from apps.api.section_projection import section_breakdown_row, section_preference_fields
from apps.api.section_queries import (
    active_report_sections,
    latest_section_snapshots,
    section_accounts,
    section_projects,
    traded_calculator_kind,
)
from apps.api.sharing import (
    market_scopes_for_workspace,
    scoped_market_rows,
    unplaced_resources,
    visible_market_rows_for_workspace,
)
from apps.api.transaction_projection import (
    CalculationTransaction,
    calculation_identifier_scheme,
    calculation_row,
)
from apps.api.transaction_queries import transaction_calculation_rows_for_workspace
from apps.common.section_preferences import (
    effective_overview_sections,
    effective_portfolio_sections,
)
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import (
    Instrument,
    StockSplit,
)
from apps.portfolio.models import ManualAsset
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceSection
from apps.workspaces.section_templates import PatrimonyBucket, SectionEngine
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
    current_workspace: Workspace,
    kind: str,
    *,
    accounts: QuerySet[Account] | None = None,
    fx: ReportFx | None = None,
) -> _PreparedAnalysisMarketData:
    scopes = market_price_scopes(current_workspace, kind, accounts)
    prices = calculation_price_rows_for_workspace(current_workspace, kind, scopes=scopes, fx=fx)
    key = "symbol" if kind == "crypto" else "isin"
    price_map = {row[key]: row["precio"] for row in prices}
    if kind == "stock":
        split_rows = (
            visible_market_rows_for_workspace(current_workspace, StockSplit)
            if accounts is None
            else scoped_market_rows(StockSplit, scopes)
        )
        splits = stock_split_calculation_rows(
            split_rows.select_related("instrument").prefetch_related("instrument__identifiers")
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
    include_exact_quantity: bool = False,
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
        return calculate_crypto_positions(
            rows, prepared.price_map, include_exact_quantity=include_exact_quantity
        )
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
    accounts: QuerySet[Account] | None = None,
    fx: ReportFx | None = None,
) -> dict[str, Any] | list[dict[str, Any]]:
    rows = transaction_calculation_rows_for_workspace(
        current_workspace, kind, selected_account, accounts=accounts
    )
    positions = _analyzed_positions(
        kind,
        rows,
        _prepare_analysis_market_data(current_workspace, kind, accounts=accounts, fx=fx),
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


def _manual_portfolio_items(manual_assets: Iterable[ManualAsset]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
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
                "patrimony_bucket": PatrimonyBucket.INVESTED,
            }
        )

    return result


def _project_portfolio_item(project: dict[str, Any]) -> dict[str, Any] | None:
    value = live_capital(project)
    if value <= 0:
        return None
    platform = str(project.get("platform") or "Inmobiliario")
    return {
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
        "patrimony_bucket": PatrimonyBucket.INVESTED,
    }


def _traded_portfolio_item(
    kind: str, account: Account, position: dict[str, Any]
) -> dict[str, Any] | None:
    value = number(position.get("valor_actual"))
    if value <= 0:
        return None
    default_classes = {"fund": "Fondos", "stock": "Acciones y ETF", "crypto": "Crypto"}
    default_subtypes = {
        "fund": "Fondo de inversión",
        "stock": "Acción o ETF",
        "crypto": "Criptomoneda",
    }
    asset_id = position["symbol" if kind == "crypto" else "isin"]
    return {
        "id": f"{kind}:{account.pk}:{asset_id}",
        "nombre": position.get("nombre") or asset_id,
        "identificador": asset_id,
        "clase": position.get("tipo") or default_classes[kind],
        "subtipo": position.get("subtipo") or default_subtypes[kind],
        "cuenta": account.name,
        "cuenta_id": f"{kind}:{account.pk}",
        "plataforma": provider_name(account),
        "valor": value,
        "origen": kind,
        "patrimony_bucket": PatrimonyBucket.INVESTED,
    }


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
    fx = ReportFx(persist=True)
    for kind, account_kind in account_kinds.items():
        eligible = kind_accounts_for_workspace(current_workspace, account_kind)
        accounts = list(eligible.select_related("provider"))
        if not accounts:
            continue
        rows_by_account = _group_rows_by_account(
            transaction_calculation_rows_for_workspace(current_workspace, kind, accounts=eligible)
        )
        eligible_accounts: list[tuple[Account, list[dict[str, Any]]]] = []
        for account in accounts:
            account_rows = rows_by_account.get(str(account.pk))
            if account_rows:
                eligible_accounts.append((account, account_rows))
        if not eligible_accounts:
            continue
        market_data = _prepare_analysis_market_data(
            current_workspace, kind, accounts=eligible, fx=fx
        )
        for account, account_rows in eligible_accounts:
            positions = _analyzed_positions(
                kind,
                account_rows,
                market_data,
                account=account if kind == "fund" else None,
                ignore_savebacks=ignore_savebacks,
                stock_calculator=stock_calculator,
            )
            for position in positions:
                item = _traded_portfolio_item(kind, account, position)
                if item is not None:
                    result.append(item)

    return result


def portfolio_report(
    current_workspace: Workspace,
    *,
    user: User | None = None,
    ignore_savebacks: bool = False,
    stock_calculator: StockPositionCalculator = calculate_stock_positions,
    scope: Literal["portfolio", "overview"] = "portfolio",
) -> dict[str, Any]:
    sections = active_report_sections(current_workspace)
    if sections is not None:
        return _section_portfolio_report(
            current_workspace,
            sections,
            user,
            ignore_savebacks=ignore_savebacks,
            stock_calculator=stock_calculator,
            scope=scope,
        )
    include_manual = (
        effective_overview_sections(user, current_workspace).include_manual_assets
        if scope == "overview" and user is not None
        else effective_portfolio_sections(user, current_workspace).include_manual_assets
    )
    result = (
        _manual_portfolio_items(summary_manual_assets_for_workspace(current_workspace))
        if include_manual
        else []
    )
    for project in real_estate_records_for_workspace(current_workspace):
        item = _project_portfolio_item(project)
        if item is not None:
            result.append(item)
    result.extend(
        _traded_portfolio_items(
            current_workspace, ignore_savebacks=ignore_savebacks, stock_calculator=stock_calculator
        )
    )
    return _portfolio_response(result)


def _portfolio_response(result: list[dict[str, Any]]) -> dict[str, Any]:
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


def _section_analysis_market_data(
    workspace: Workspace,
    instruments: dict[UUID, Instrument],
    accounts: QuerySet[Account],
    fx: ReportFx,
    *,
    skip_missing_fx: bool,
) -> dict[str, _PreparedAnalysisMarketData]:
    scopes = market_scopes_for_workspace(workspace, instruments, accounts=accounts)
    prepared = {
        kind: _PreparedAnalysisMarketData(price_map={}) for kind in ("fund", "stock", "crypto")
    }
    base_currency = normalize_currency(workspace.base_currency)
    for price in selected_prices_in_scopes(scopes):
        kind = traded_calculator_kind(price.instrument.kind)
        try:
            conversion = fx.conversion(
                scopes[price.instrument_id], price.currency, price.quoted_at.date()
            )
        except CurrencyConversionError:
            if not skip_missing_fx:
                raise
            continue
        row = price_calculation_row(
            price,
            converted_price=price.close * conversion.rate,
            base_currency=base_currency,
            fx_rate=conversion.rate,
            fx_rate_date=conversion.rate_date,
            fx_source=conversion.source,
        )
        prepared[kind].price_map[row["symbol" if kind == "crypto" else "isin"]] = row["precio"]
    stock_scopes = {
        pk: scope
        for pk, scope in scopes.items()
        if traded_calculator_kind(instruments[pk].kind) == "stock"
    }
    prepared["stock"].splits.extend(
        stock_split_calculation_rows(
            scoped_market_rows(StockSplit, stock_scopes)
            .select_related("instrument")
            .prefetch_related("instrument__identifiers")
        )
    )
    for instrument in instruments.values():
        if instrument.kind == Instrument.Kind.FUND:
            row = instrument_calculation_row(instrument)
            prepared["fund"].fund_map[row["isin"]] = row
    return prepared


def section_traded_items(
    workspace: Workspace,
    sections: list[WorkspaceSection],
    fx: ReportFx,
    *,
    ignore_savebacks: bool = False,
    stock_calculator: StockPositionCalculator = calculate_stock_positions,
    skip_missing_fx: bool = False,
) -> list[dict[str, Any]]:
    traded = {
        section.pk: section
        for section in sections
        if section.engine == SectionEngine.TRADED_PORTFOLIO
    }
    eligible = section_accounts(
        workspace,
        traded.values(),
        unplaced=unplaced_resources(workspace, Account).filter(
            tracking_mode=Account.TrackingMode.TRADED
        ),
    )
    accounts = {account.pk: account for account in eligible}
    rows_by_group: dict[tuple[UUID, str], list[dict[str, Any]]] = defaultdict(list)
    instruments_by_id: dict[UUID, Instrument] = {}
    instruments_by_kind_identity: dict[tuple[str, str], Instrument] = {}
    projected = [
        CalculationTransaction(*values)
        for values in Transaction.objects.filter(account_id__in=accounts)
        .order_by("trade_date", "created_at", "pk")
        .values_list(*CalculationTransaction._fields)
    ]
    if projected:
        instruments_by_id = {
            item.pk: item
            for item in Instrument.objects.filter(
                pk__in={row.instrument_id for row in projected}
            ).prefetch_related("identifiers")
        }
        identities = {
            pk: identifier(instrument, calculation_identifier_scheme(instrument.kind))
            for pk, instrument in instruments_by_id.items()
        }
        for trade in projected:
            instrument = instruments_by_id.get(trade.instrument_id)
            if instrument is None:
                continue
            kind = traded_calculator_kind(instrument.kind)
            identity = identities[instrument.pk]
            instruments_by_kind_identity[kind, identity] = instrument
            rows_by_group[trade.account_id, kind].append(
                calculation_row(
                    trade,
                    kind=instrument.kind,
                    identity=identity,
                    instrument_name=instrument.name,
                    account_name=trade.account__name,
                    platform=(
                        trade.account__provider__name
                        if trade.account__provider__name is not None
                        else trade.account__provider_label
                    ),
                )
            )
    prepared = _section_analysis_market_data(
        workspace, instruments_by_id, eligible, fx, skip_missing_fx=skip_missing_fx
    )
    result: list[dict[str, Any]] = []
    for (account_id, kind), rows in rows_by_group.items():
        account = accounts[account_id]
        section = traded[account.visible_section_id] if account.visible_section_id else None
        section_ignore_savebacks = ignore_savebacks or bool(
            section is not None
            and section.config.get("enable_savebacks")
            and section.config.get("exclude_savebacks")
        )
        positions = _analyzed_positions(
            kind,
            rows,
            prepared[kind],
            account=account,
            ignore_savebacks=section_ignore_savebacks,
            stock_calculator=stock_calculator,
        )
        for position in positions:
            item = _traded_portfolio_item(kind, account, position)
            if item is None:
                continue
            instrument = instruments_by_kind_identity[kind, item["identificador"]]
            result.append(
                {
                    **item,
                    "origen": instrument.kind,
                    "patrimony_bucket": (
                        section.patrimony_bucket if section else PatrimonyBucket.INVESTED
                    ),
                    **(
                        {"section_id": str(section.pk), "section_name": section.name}
                        if section
                        else {}
                    ),
                    "currency": instrument.quote_currency
                    or position.get("moneda")
                    or workspace.base_currency,
                }
            )
    return result


def _section_portfolio_report(
    workspace: Workspace,
    sections: list[WorkspaceSection],
    user: User | None,
    *,
    ignore_savebacks: bool,
    stock_calculator: StockPositionCalculator,
    scope: Literal["portfolio", "overview"] = "portfolio",
) -> dict[str, Any]:
    preference = (
        effective_overview_sections(user, workspace)
        if scope == "overview" and user is not None
        else effective_portfolio_sections(user, workspace)
    )
    selected_ids = set(preference.included_section_ids)
    selected = [section for section in sections if section.pk in selected_ids]
    selected_by_id = {section.pk: section for section in selected}
    balance_sections = [
        section for section in selected if section.engine == SectionEngine.BALANCE_ACCOUNTS
    ]
    accounts = {account.pk: account for account in section_accounts(workspace, balance_sections)}
    result: list[dict[str, Any]] = []
    fx = ReportFx()
    for snapshot, value in latest_section_snapshots(accounts, fx):
        account = accounts[snapshot.account_id]
        assert account.visible_section_id is not None
        section = selected_by_id[account.visible_section_id]
        result.append(
            {
                "id": f"balance:{account.pk}",
                "nombre": account.name,
                "identificador": "",
                "clase": section.name,
                "subtipo": account.subtype,
                "cuenta": account.name,
                "cuenta_id": f"balance:{account.pk}",
                "plataforma": provider_name(account),
                "valor": float(value),
                "origen": "balance_account",
                "patrimony_bucket": section.patrimony_bucket,
                "section_id": str(section.pk),
                "section_name": section.name,
            }
        )
    for section_id, project in section_projects(workspace, selected, include_unplaced=True):
        item = _project_portfolio_item(project)
        if item is not None:
            if section_id is not None:
                section = selected_by_id[section_id]
                item.update(
                    section_id=str(section_id),
                    section_name=section.name,
                    patrimony_bucket=section.patrimony_bucket,
                )
            result.append(item)
    result.extend(
        section_traded_items(
            workspace,
            selected,
            fx,
            ignore_savebacks=ignore_savebacks,
            stock_calculator=stock_calculator,
        )
    )
    values: dict[str, float] = defaultdict(float)
    for item in result:
        if "section_id" in item:
            values[item["section_id"]] += item["valor"]
    manual = (
        _manual_portfolio_items(summary_manual_assets_for_workspace(workspace))
        if preference.include_manual_assets
        else []
    )
    return {
        **_portfolio_response(result + manual),
        **section_preference_fields("portfolio", preference),
        "section_breakdown": [
            section_breakdown_row(
                section, values[str(section.pk)], included=section.pk in selected_ids
            )
            for section in sections
        ],
        "manual_assets_value": round(sum((item["valor"] for item in manual), 0.0), 2),
    }
