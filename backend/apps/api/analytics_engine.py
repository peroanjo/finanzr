"""Canonical scope resolver and quantitative analytics engine for custom boards."""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import chain
from typing import Any
from uuid import UUID

from django.utils import timezone

from apps.accounts.models import Account, AccountSnapshot
from apps.analytics.models import AnalyticsWidget
from apps.api.analytics_benchmarks import (
    BenchmarkSpec,
    fetch_benchmark_prices,
    resolve_benchmark_ref,
)
from apps.api.analytics_catalog import (
    ENGINE_BALANCE,
    ENGINE_CASHFLOW,
    ENGINE_MANUAL,
    ENGINE_TRADED,
    METRICS_BY_KEY,
    TRAILING_CAGR_YEARS,
)
from apps.api.market_data_projection import (
    StockSplitCalculationRow,
    instrument_calculation_row,
    stock_split_calculation_rows,
)
from apps.api.market_queries import selected_prices_in_scopes
from apps.api.portfolio_queries import summary_manual_assets_for_workspace
from apps.api.projection import identifier, number, provider_name
from apps.api.real_estate_projection import real_estate_row
from apps.api.report_fx import ReportFx
from apps.api.section_queries import (
    active_report_sections,
    section_accounts,
    section_projects,
    snapshot_base_amounts,
    traded_calculator_kind,
)
from apps.api.sharing import (
    market_scopes_for_workspace,
    scoped_market_rows,
    unplaced_resources,
    visible_accounts_for_workspace,
    visible_resources_for_workspace,
)
from apps.api.transaction_projection import (
    calculation_identifier_scheme,
    calculation_row,
)
from apps.common.models import InstallationSettings
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.history import get_batch_instrument_charts
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    StockSplit,
    WorkspaceMarketPriceOverride,
)
from apps.market_data.yahoo import MarketDataError
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction
from apps.workspaces.models import Workspace, WorkspaceSection
from apps.workspaces.section_templates import SectionEngine
from finanzr.domain.analytics import (
    RelativeMetricsSummary,
    SeriesMetricsSummary,
    TimedPoint,
    TwrPoint,
    calculate_benchmark_pme_series,
    calculate_relative_metrics,
    calculate_trailing_annualized_return,
    calculate_twr_series,
    summarize_series_metrics,
)
from finanzr.domain.crypto import calculate_crypto_positions
from finanzr.domain.funds import calculate_fund_positions, calculate_fund_realized_pnl
from finanzr.domain.investment_performance import (
    investment_performance_valuations,
)
from finanzr.domain.money import ZERO, decimal
from finanzr.domain.real_estate import live_capital, live_capital_for_month
from finanzr.domain.stocks import calculate_stock_positions
from finanzr.domain.traded_history import monthly_traded_values

_BUY_OPS = frozenset(
    {"SUSCRIPCION", "SUSCR.POR TRASPASO I", "Compra", "BUY", "buy", "Buy", "compra"}
)
_SELL_OPS = frozenset(
    {"REEMBOLSO", "REEMB.POR TRASPASO I", "Venta", "SELL", "sell", "Sell", "venta"}
)
_TRANSFER_IN = "SUSCR.POR TRASPASO I"
_TRANSFER_OUT = "REEMB.POR TRASPASO I"
_MONTH_OFFSETS = {"3m": 3, "6m": 6, "1y": 12, "2y": 24, "5y": 60}


@dataclass(frozen=True, slots=True)
class AssetLeaf:
    """Canonical deduplicated leaf asset inside a workspace."""

    leaf_key: str
    engine: str  # balance_accounts | traded_portfolio | cashflow_projects | manual_asset
    label: str
    sublabel: str
    section_id: str | None
    section_name: str
    account_id: str | None
    account_name: str
    instrument_id: str | None
    instrument_name: str
    project_id: str | None
    manual_asset_id: str | None
    kind: str
    asset_class: str
    currency: str
    provider: str
    current_value: Decimal
    invested_capital: Decimal | None
    unrealized_pnl: Decimal | None
    realized_pnl: Decimal | None
    total_pnl: Decimal | None
    supports_history: bool
    is_open: bool
    calc_kind: str = ""
    instrument_identity: str = ""
    raw_txs: tuple[dict[str, Any], ...] = ()
    monthly_points: tuple[TimedPoint, ...] = ()


def _month_end_date(month: str) -> date:
    year = int(month[:4])
    mon = int(month[5:7])
    return date(year, mon, monthrange(year, mon)[1])


def _subtract_months(anchor: date, months: int) -> date:
    month_index = anchor.year * 12 + anchor.month - 1 - months
    year, month = divmod(month_index, 12)
    day = min(anchor.day, monthrange(year, month + 1)[1])
    return date(year, month + 1, day)


def _subtract_calendar_years(anchor: date, years: int) -> date:
    """Shift ``anchor`` back by ``years`` calendar years (clamping Feb 29 -> Feb 28)."""
    target_year = anchor.year - years
    try:
        return anchor.replace(year=target_year)
    except ValueError:
        return date(target_year, 2, 28)


def _trailing_fetch_start(end_date: date, max_years: int) -> date:
    """Return a history start date with buffer to anchor trailing N-year returns."""
    return _subtract_calendar_years(end_date, max_years) - timedelta(days=31)


def _resolve_timeframe_bounds(
    timeframe: dict[str, Any],
    *,
    today: date,
) -> tuple[date | None, date]:
    range_name = str(timeframe.get("range") or "1y")
    if range_name == "all":
        return None, today
    if range_name == "ytd":
        return date(today.year, 1, 1), today
    if range_name == "custom":
        start_raw = timeframe.get("start")
        end_raw = timeframe.get("end")
        start = (
            start_raw
            if isinstance(start_raw, date)
            else date.fromisoformat(str(start_raw))
            if start_raw
            else None
        )
        end = (
            end_raw
            if isinstance(end_raw, date)
            else date.fromisoformat(str(end_raw))
            if end_raw
            else today
        )
        return start, end
    months = _MONTH_OFFSETS.get(range_name, 12)
    return _subtract_months(today, months), today


def _canonical_currency(raw: object, fallback: str) -> str:
    try:
        normalized = normalize_currency(raw, default=fallback)
    except CurrencyConversionError:
        return fallback
    return "GBP" if normalized == "GBp" else normalized


def _dec_or_none(value: Decimal | None) -> float | None:
    return round(float(value), 6) if value is not None else None


def _currency_or_none(value: Decimal | None) -> float | None:
    return round(float(value), 2) if value is not None else None


def _ratio_or_none(value: Decimal | None) -> float | None:
    return round(float(value), 4) if value is not None else None


@dataclass
class AnalyticsExecutionContext:
    """Per-request shared data loader for executing one or many custom widgets."""

    workspace: Workspace
    today: date = field(default_factory=timezone.localdate)
    fx: ReportFx = field(default_factory=ReportFx)
    _loaded: bool = False
    _sections: list[WorkspaceSection] = field(default_factory=list)
    _sections_by_id: dict[str, WorkspaceSection] = field(default_factory=dict)
    _accounts_by_id: dict[str, Account] = field(default_factory=dict)
    _account_section_map: dict[str, str | None] = field(default_factory=dict)
    _leaves: list[AssetLeaf] = field(default_factory=list)
    _leaves_by_key: dict[str, AssetLeaf] = field(default_factory=dict)
    _splits_by_kind: dict[str, list[StockSplitCalculationRow]] = field(default_factory=dict)
    _daily_prices_by_instrument: dict[UUID, list[tuple[str, Decimal]]] = field(default_factory=dict)
    _daily_prices_loaded: bool = False
    _instruments_by_id: dict[UUID, Instrument] = field(default_factory=dict)
    _identity_by_instrument: dict[UUID, str] = field(default_factory=dict)
    _market_scopes: dict[UUID, Workspace] = field(default_factory=dict)
    _monthly_closes: dict[str, dict[str, tuple[date, Decimal]]] | None = None
    _traded_monthly_points: dict[str, tuple[TimedPoint, ...]] = field(default_factory=dict)
    _benchmark_cache: dict[
        tuple[str, date | None, date, str],
        tuple[BenchmarkSpec | None, list[tuple[date, Decimal]]],
    ] = field(default_factory=dict)
    _total_net_worth: Decimal = ZERO

    @property
    def base_currency(self) -> str:
        return _canonical_currency(self.workspace.base_currency, "EUR")

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self._load_sections_and_accounts()
        self._load_balance_leaves()
        self._load_traded_leaves()
        self._load_cashflow_leaves()
        self._load_manual_leaves()
        self._leaves_by_key = {leaf.leaf_key: leaf for leaf in self._leaves}
        self._total_net_worth = sum((leaf.current_value for leaf in self._leaves), ZERO)

    def _load_sections_and_accounts(self) -> None:
        active_sections = active_report_sections(self.workspace)
        self._sections = active_sections or []
        self._sections_by_id = {str(section.pk): section for section in self._sections}

        if active_sections is not None:
            unplaced = unplaced_resources(self.workspace, Account)
            placed = section_accounts(self.workspace, self._sections, unplaced=unplaced)
            for placed_account in placed:
                acc_id = str(placed_account.pk)
                self._accounts_by_id[acc_id] = placed_account
                vis_sec = getattr(placed_account, "visible_section_id", None)
                self._account_section_map[acc_id] = str(vis_sec) if vis_sec else None
        else:
            accounts = (
                visible_accounts_for_workspace(self.workspace)
                .filter(archived_at__isnull=True)
                .select_related("provider", "workspace")
            )
            for plain_account in accounts:
                acc_id = str(plain_account.pk)
                self._accounts_by_id[acc_id] = plain_account
                self._account_section_map[acc_id] = (
                    str(plain_account.section_id) if plain_account.section_id else None
                )

    def _section_name(self, section_id: str | None) -> str:
        if section_id and section_id in self._sections_by_id:
            return self._sections_by_id[section_id].name
        return ""

    def _load_balance_leaves(self) -> None:
        balance_accounts = [
            account
            for account in self._accounts_by_id.values()
            if account.tracking_mode == Account.TrackingMode.BALANCE
        ]
        if not balance_accounts:
            return

        snapshots_by_account: dict[UUID, list[AccountSnapshot]] = defaultdict(list)
        all_snaps = list(
            AccountSnapshot.objects.filter(account__in=balance_accounts)
            .select_related("account__workspace")
            .order_by("account_id", "date")
        )
        self.fx.prefetch(
            (snap.account.workspace, snap.currency or snap.account.currency, snap.date)
            for snap in all_snaps
            if snap.base_value is None
            or snap.base_contribution is None
            or snap.base_earnings is None
        )
        for snap in all_snaps:
            snapshots_by_account[snap.account_id].append(snap)

        for account in sorted(balance_accounts, key=lambda item: (item.name.lower(), str(item.pk))):
            acc_id = str(account.pk)
            sec_id = self._account_section_map.get(acc_id)
            snaps = snapshots_by_account.get(account.pk, [])
            monthly_map: dict[str, tuple[date, Decimal, Decimal, Decimal]] = {}
            total_earnings = ZERO
            for snap in snaps:
                amounts = snapshot_base_amounts(snap, self.fx)
                if amounts.value is None:
                    continue
                contrib = amounts.contribution or ZERO
                earn = amounts.earnings or ZERO
                month_key = snap.date.isoformat()[:7]
                prev = monthly_map.get(month_key)
                if prev is None or snap.date >= prev[0]:
                    monthly_map[month_key] = (snap.date, amounts.value, contrib, earn)
                total_earnings += earn

            points: list[TimedPoint] = []
            for month_key in sorted(monthly_map):
                snap_date, val, contrib, _earn = monthly_map[month_key]
                points.append(TimedPoint(date=snap_date, value=val, cashflow=contrib))

            current_val = points[-1].value if points else ZERO
            invested = max(ZERO, current_val - total_earnings) if points else ZERO
            total_pnl = total_earnings if points else ZERO
            asset_class = account.subtype or (
                "Savings" if account.kind == Account.Kind.SAVINGS else "Investment balance"
            )
            currency = _canonical_currency(account.currency, self.base_currency)
            self._leaves.append(
                AssetLeaf(
                    leaf_key=f"balance_account:{acc_id}",
                    engine=ENGINE_BALANCE,
                    label=account.name,
                    sublabel=self._section_name(sec_id) or provider_name(account),
                    section_id=sec_id,
                    section_name=self._section_name(sec_id),
                    account_id=acc_id,
                    account_name=account.name,
                    instrument_id=None,
                    instrument_name="",
                    project_id=None,
                    manual_asset_id=None,
                    kind=account.kind,
                    asset_class=asset_class,
                    currency=currency,
                    provider=provider_name(account),
                    current_value=current_val,
                    invested_capital=invested,
                    unrealized_pnl=None,
                    realized_pnl=None,
                    total_pnl=total_pnl,
                    supports_history=bool(points),
                    is_open=current_val > ZERO,
                    monthly_points=tuple(points),
                )
            )

    def _load_traded_leaves(self) -> None:
        traded_accounts = [
            account
            for account in self._accounts_by_id.values()
            if account.tracking_mode == Account.TrackingMode.TRADED
        ]
        if not traded_accounts:
            return

        account_map = {account.pk: account for account in traded_accounts}
        tx_rows = list(
            Transaction.objects.filter(account__in=traded_accounts)
            .select_related("account__provider", "account__workspace", "instrument")
            .prefetch_related("instrument__identifiers")
            .order_by("trade_date", "created_at", "pk")
        )
        if not tx_rows:
            return

        instruments: dict[UUID, Instrument] = {}
        txs_by_leaf: dict[tuple[UUID, UUID], list[Transaction]] = defaultdict(list)
        for tx in tx_rows:
            instruments[tx.instrument_id] = tx.instrument
            txs_by_leaf[(tx.account_id, tx.instrument_id)].append(tx)

        self._instruments_by_id = instruments
        instrument_ids = tuple(instruments.keys())
        scopes = market_scopes_for_workspace(self.workspace, instrument_ids)
        self._market_scopes = scopes

        # Spot prices & workspace overrides
        spot_price_rows = selected_prices_in_scopes(scopes)
        self.fx.prefetch(
            (scopes[row.instrument_id], row.currency, row.quoted_at.date())
            for row in spot_price_rows
            if row.instrument_id in scopes
        )
        spot_by_instrument = {row.instrument_id: row for row in spot_price_rows}
        price_map: dict[str, float] = {}
        identity_by_instrument: dict[UUID, str] = {}
        for inst_uuid, inst in instruments.items():
            scheme = calculation_identifier_scheme(inst.kind)
            ident = identifier(inst, scheme) or str(inst_uuid)
            identity_by_instrument[inst_uuid] = ident
            spot = spot_by_instrument.get(inst_uuid)
            if spot is not None:
                try:
                    rate = self.fx.conversion(
                        scopes[inst_uuid], spot.currency, spot.quoted_at.date()
                    ).rate
                except CurrencyConversionError:
                    continue
                price_map[ident] = number(spot.close * rate)
        self._identity_by_instrument = identity_by_instrument

        # Splits grouped by calculator kind
        all_splits = (
            scoped_market_rows(StockSplit, scopes)
            .filter(instrument_id__in=instrument_ids)
            .select_related("instrument")
            .prefetch_related("instrument__identifiers")
        )
        splits_by_kind: dict[str, list[StockSplitCalculationRow]] = defaultdict(list)
        for kind_value in (Instrument.Kind.FUND, Instrument.Kind.STOCK, Instrument.Kind.CRYPTO):
            matching_ids = [
                inst_uuid
                for inst_uuid, inst in instruments.items()
                if traded_calculator_kind(inst.kind) == kind_value
            ]
            if not matching_ids:
                continue
            rows = stock_split_calculation_rows(all_splits.filter(instrument_id__in=matching_ids))
            splits_by_kind[kind_value] = rows
        self._splits_by_kind = dict(splits_by_kind)

        # Build fund metadata map for fund positions
        fund_map: dict[str, dict[str, Any]] = {
            identity_by_instrument[inst_uuid]: instrument_calculation_row(inst)
            for inst_uuid, inst in instruments.items()
            if inst.kind == Instrument.Kind.FUND
        }

        for (acc_uuid, inst_uuid), leaf_txs in sorted(
            txs_by_leaf.items(),
            key=lambda item: (
                instruments[item[0][1]].name.lower(),
                account_map[item[0][0]].name.lower(),
            ),
        ):
            account = account_map[acc_uuid]
            inst = instruments[inst_uuid]
            acc_id = str(acc_uuid)
            inst_id_str = str(inst_uuid)
            sec_id = self._account_section_map.get(acc_id)
            calc_kind = traded_calculator_kind(inst.kind)
            ident = identity_by_instrument[inst_uuid]
            acc_provider = provider_name(account)

            calc_rows = [
                calculation_row(
                    tx,
                    kind=calc_kind,
                    identity=ident,
                    instrument_name=inst.name,
                    account_name=account.name,
                    platform=acc_provider,
                )
                for tx in leaf_txs
            ]

            current_val = ZERO
            invested = ZERO
            unrealized = ZERO
            realized = ZERO
            splits_for_kind = splits_by_kind.get(calc_kind, [])

            if calc_kind == Instrument.Kind.FUND:
                positions = calculate_fund_positions(calc_rows, fund_map, price_map)
                realized = decimal(calculate_fund_realized_pnl(calc_rows))
                for pos in positions:
                    pos_invested = decimal(pos.get("total_invertido"))
                    pos_val = (
                        decimal(pos.get("valor_actual"))
                        if pos.get("valor_actual") is not None
                        else pos_invested
                    )
                    current_val += pos_val
                    invested += pos_invested
                    unrealized += decimal(pos.get("pnl"))
            elif calc_kind == Instrument.Kind.CRYPTO:
                positions = calculate_crypto_positions(calc_rows, price_map)
                for pos in positions:
                    pos_invested = decimal(pos.get("coste_total"))
                    pos_val = (
                        decimal(pos.get("valor_actual"))
                        if pos.get("valor_actual") is not None
                        else pos_invested
                    )
                    current_val += pos_val
                    invested += pos_invested
                    unrealized += decimal(pos.get("pnl"))
                    realized += decimal(pos.get("pnl_realizada"))
            else:
                positions = calculate_stock_positions(calc_rows, price_map, splits_for_kind)
                for pos in positions:
                    pos_invested = decimal(pos.get("coste_total"))
                    pos_val = (
                        decimal(pos.get("valor_actual"))
                        if pos.get("valor_actual") is not None
                        else pos_invested
                    )
                    current_val += pos_val
                    invested += pos_invested
                    unrealized += decimal(pos.get("pnl"))
                    realized += decimal(pos.get("pnl_realizada"))

            total_pnl = unrealized + realized

            currency = _canonical_currency(
                inst.quote_currency or account.currency, self.base_currency
            )
            meta = inst.metadata if isinstance(inst.metadata, dict) else {}
            raw_class = meta.get("asset_class") or meta.get("clase_activo") or ""
            asset_class = str(raw_class).strip() or inst.kind.capitalize()
            self._leaves.append(
                AssetLeaf(
                    leaf_key=f"position:{acc_id}:{inst_id_str}",
                    engine=ENGINE_TRADED,
                    label=f"{inst.name} ({account.name})",
                    sublabel=account.name,
                    section_id=sec_id,
                    section_name=self._section_name(sec_id),
                    account_id=acc_id,
                    account_name=account.name,
                    instrument_id=inst_id_str,
                    instrument_name=inst.name,
                    project_id=None,
                    manual_asset_id=None,
                    kind=inst.kind,
                    asset_class=asset_class,
                    currency=currency,
                    provider=acc_provider,
                    current_value=current_val,
                    invested_capital=invested,
                    unrealized_pnl=unrealized,
                    realized_pnl=realized,
                    total_pnl=total_pnl,
                    supports_history=bool(calc_rows),
                    is_open=current_val > ZERO,
                    calc_kind=calc_kind,
                    instrument_identity=ident,
                    raw_txs=tuple(calc_rows),
                    monthly_points=(),
                )
            )

    def _ensure_monthly_closes(self) -> dict[str, dict[str, tuple[date, Decimal]]]:
        if self._monthly_closes is None:
            self._monthly_closes = self._build_monthly_closes(
                self._identity_by_instrument, self._market_scopes
            )
        return self._monthly_closes

    def _leaf_monthly_points(self, leaf: AssetLeaf) -> tuple[TimedPoint, ...]:
        if leaf.engine != ENGINE_TRADED:
            return leaf.monthly_points
        cached = self._traded_monthly_points.get(leaf.leaf_key)
        if cached is not None:
            return cached
        points = tuple(
            self._build_traded_monthly_points(
                list(leaf.raw_txs),
                leaf.calc_kind,
                self._ensure_monthly_closes(),
                self._splits_by_kind.get(leaf.calc_kind, []),
                leaf.current_value,
            )
        )
        self._traded_monthly_points[leaf.leaf_key] = points
        return points

    def _build_monthly_closes(
        self,
        identity_by_instrument: dict[UUID, str],
        scopes: dict[UUID, Workspace],
    ) -> dict[str, dict[str, tuple[date, Decimal]]]:
        if not identity_by_instrument:
            return {}
        prices = list(
            MarketPrice.objects.filter(
                instrument_id__in=identity_by_instrument,
                granularity__in=(
                    MarketPrice.Granularity.MONTH,
                    MarketPrice.Granularity.WEEK,
                    MarketPrice.Granularity.DAY,
                    MarketPrice.Granularity.SPOT,
                ),
            ).order_by("instrument_id", "quoted_at", "created_at")
        )
        overrides = list(
            scoped_market_rows(WorkspaceMarketPriceOverride, scopes).order_by(
                "instrument_id", "quoted_at"
            )
        )
        all_rows: list[MarketPrice | WorkspaceMarketPriceOverride] = list(chain(prices, overrides))
        self.fx.prefetch(
            (scopes[row.instrument_id], row.currency, row.quoted_at.date())
            for row in all_rows
            if row.instrument_id in scopes
        )
        prices_by_month: dict[str, dict[str, tuple[date, Decimal]]] = {}
        for price in all_rows:
            ident = identity_by_instrument.get(price.instrument_id)
            if not ident:
                continue
            quoted_date = price.quoted_at.date()
            try:
                rate = self.fx.conversion(
                    scopes[price.instrument_id], price.currency, quoted_date
                ).rate
            except CurrencyConversionError:
                continue
            by_inst = prices_by_month.setdefault(quoted_date.isoformat()[:7], {})
            previous = by_inst.get(ident)
            if previous is None or quoted_date >= previous[0]:
                by_inst[ident] = (quoted_date, price.close * rate)
        return prices_by_month

    def _build_traded_monthly_points(
        self,
        calc_rows: list[dict[str, Any]],
        calc_kind: str,
        monthly_closes: dict[str, dict[str, tuple[date, Decimal]]],
        splits: list[StockSplitCalculationRow],
        current_value: Decimal,
    ) -> list[TimedPoint]:
        if not calc_rows:
            return []
        first_month = min(str(row.get("fecha_operacion") or "")[:7] for row in calc_rows)
        if not first_month or len(first_month) != 7:
            return []
        end_month = self.today.isoformat()[:7]
        months: list[str] = []
        year, month = int(first_month[:4]), int(first_month[5:7])
        end_y, end_m = int(end_month[:4]), int(end_month[5:7])
        while (year, month) <= (end_y, end_m):
            months.append(f"{year:04d}-{month:02d}")
            month += 1
            if month > 12:
                month = 1
                year += 1

        prices_by_month = {
            month_key: {ident: price for ident, (_d, price) in by_inst.items()}
            for month_key, by_inst in monthly_closes.items()
        }
        monthly_vals = monthly_traded_values(
            kind=calc_kind,
            ordered_months=months,
            transaction_rows=calc_rows,
            prices_by_month=prices_by_month,
            split_rows=splits,
        )
        # External cash flows per month
        cashflows_by_month: dict[str, Decimal] = defaultdict(Decimal)
        for row in calc_rows:
            op = str(row.get("tipo_operacion") or "")
            if row.get("es_saveback"):
                continue
            month_key = str(row.get("fecha_operacion") or "")[:7]
            amt = decimal(
                row.get("importe_base")
                if row.get("importe_base") not in (None, "")
                else row.get("importe_neto")
            )
            if op in _BUY_OPS:
                cashflows_by_month[month_key] += amt
            elif op in _SELL_OPS:
                cashflows_by_month[month_key] -= amt

        points: list[TimedPoint] = []
        for idx, month_key in enumerate(months):
            val = decimal(monthly_vals[idx])
            if idx == len(months) - 1 and current_value > ZERO:
                val = current_value
            cf = cashflows_by_month.get(month_key, ZERO)
            if val <= ZERO and cf == ZERO and not points:
                continue
            point_date = self.today if month_key == end_month else _month_end_date(month_key)
            points.append(TimedPoint(date=point_date, value=val, cashflow=cf))
        return points

    def _ensure_daily_prices_loaded(
        self,
        *,
        required_instruments: list[tuple[UUID, date | None]] | None = None,
        end_date: date | None = None,
    ) -> None:
        if not self._instruments_by_id:
            return
        if not self._daily_prices_loaded:
            self._daily_prices_loaded = True
            self._reload_instrument_prices(tuple(self._instruments_by_id.keys()))

        # Top-up any scoped instrument whose persistent cache starts significantly
        # after its required window start (e.g. only 1y cached for a 2y chart).
        if not required_instruments:
            return
        effective_end = end_date or self.today
        requests: dict[str, tuple[Instrument | None, str]] = {}
        missing_uuids: list[UUID] = []
        min_start: date | None = None

        for inst_id, req_start in required_instruments:
            inst = self._instruments_by_id.get(inst_id)
            if inst is None:
                continue
            series = self._daily_prices_by_instrument.get(inst_id, [])
            needs_topup = len(series) < 2
            if not needs_topup and req_start is not None:
                first_date = date.fromisoformat(series[0][0])
                if first_date > req_start + timedelta(days=14):
                    needs_topup = True
            if not needs_topup:
                continue
            ticker = identifier(inst, InstrumentIdentifier.Scheme.YAHOO)
            if not ticker:
                continue
            requests[str(inst_id)] = (inst, ticker)
            missing_uuids.append(inst_id)
            if req_start is not None and (min_start is None or req_start < min_start):
                min_start = req_start

        if not requests:
            return

        fetch_start = (
            (min_start - timedelta(days=14))
            if min_start
            else (effective_end - timedelta(days=365 * 5))
        )
        span_days = (effective_end - fetch_start).days
        interval = "1wk" if span_days > 540 else "1d"
        try:
            get_batch_instrument_charts(
                requests,
                range_name="2y" if span_days > 365 else "1y",
                interval=interval,
                start=fetch_start.isoformat(),
                end=effective_end.isoformat(),
            )
        except MarketDataError:
            return
        self._reload_instrument_prices(tuple(missing_uuids))

    def _reload_instrument_prices(self, instrument_ids: tuple[UUID, ...]) -> None:
        if not instrument_ids:
            return
        by_inst_gran: dict[UUID, dict[str, dict[str, Decimal]]] = defaultdict(
            lambda: defaultdict(dict)
        )
        prices = list(
            MarketPrice.objects.filter(
                instrument_id__in=instrument_ids,
                granularity__in=(
                    MarketPrice.Granularity.MONTH,
                    MarketPrice.Granularity.WEEK,
                    MarketPrice.Granularity.DAY,
                    MarketPrice.Granularity.SPOT,
                ),
            ).order_by("instrument_id", "quoted_at", "created_at")
        )
        overrides = list(
            scoped_market_rows(WorkspaceMarketPriceOverride, self._market_scopes)
            .filter(instrument_id__in=instrument_ids)
            .order_by("instrument_id", "quoted_at")
        )
        all_price_rows: list[MarketPrice | WorkspaceMarketPriceOverride] = [
            *prices,
            *overrides,
        ]
        self.fx.prefetch(
            (self._market_scopes[row.instrument_id], row.currency, row.quoted_at.date())
            for row in all_price_rows
            if row.instrument_id in self._market_scopes
        )
        for price in prices:
            quoted_date = price.quoted_at.date()
            scope_ws = self._market_scopes.get(price.instrument_id)
            if scope_ws is None:
                continue
            try:
                rate = self.fx.conversion(scope_ws, price.currency, quoted_date).rate
            except CurrencyConversionError:
                continue
            by_inst_gran[price.instrument_id][str(price.granularity)][quoted_date.isoformat()] = (
                price.close * rate
            )

        overrides_by_inst: dict[UUID, dict[str, Decimal]] = defaultdict(dict)
        for override in overrides:
            quoted_date = override.quoted_at.date()
            scope_ws = self._market_scopes.get(override.instrument_id)
            if scope_ws is None:
                continue
            try:
                rate = self.fx.conversion(scope_ws, override.currency, quoted_date).rate
            except CurrencyConversionError:
                continue
            overrides_by_inst[override.instrument_id][quoted_date.isoformat()] = (
                override.close * rate
            )

        for inst_id in instrument_ids:
            gran_map = by_inst_gran.get(inst_id, {})
            day_map = gran_map.get(str(MarketPrice.Granularity.DAY), {})
            week_map = gran_map.get(str(MarketPrice.Granularity.WEEK), {})
            month_map = gran_map.get(str(MarketPrice.Granularity.MONTH), {})
            spot_map = gran_map.get(str(MarketPrice.Granularity.SPOT), {})
            ov_map = overrides_by_inst.get(inst_id, {})

            # Keep DAY as the authoritative series inside its span so weekly/monthly
            # weekend-timestamped bars never slip between Friday and Monday closes.
            day_min = min(day_map) if day_map else None
            day_max = max(day_map) if day_map else None

            combined: dict[str, Decimal] = {}
            for d_str, val in month_map.items():
                if day_min is None or d_str < day_min:
                    combined[d_str] = val
            for d_str, val in week_map.items():
                if day_min is None or d_str < day_min or (day_max is not None and d_str > day_max):
                    combined[d_str] = val
            combined.update(day_map)
            for d_str, val in spot_map.items():
                if day_max is None or d_str >= day_max:
                    combined[d_str] = val
            combined.update(ov_map)

            if len(combined) >= 2:
                self._daily_prices_by_instrument[inst_id] = sorted(combined.items())

    def _load_cashflow_leaves(self) -> None:
        if self._sections:
            rows = section_projects(self.workspace, self._sections, include_unplaced=True)
        else:
            tax_rate = InstallationSettings.load().default_crowdfunding_tax_rate
            projects = (
                visible_resources_for_workspace(self.workspace, RealEstateInvestment)
                .filter(archived_at__isnull=True)
                .select_related("provider", "section")
                .prefetch_related("cash_flows")
                .order_by("-start_date", "name", "id")
            )
            rows = [
                (
                    project.section_id,
                    real_estate_row(project, default_tax_rate=tax_rate),
                )
                for project in projects
            ]

        end_month = self.today.isoformat()[:7]
        for sec_uuid, row in rows:
            proj_id = str(row["id"])
            sec_id = str(sec_uuid) if sec_uuid else None
            current_val = decimal(live_capital(row))
            initial = decimal(row.get("initial_capital"))
            net_profit = decimal(row.get("net_interest") or row.get("total_interest") or 0)
            start_month = str(row.get("start_date") or "")[:7]
            points: list[TimedPoint] = []
            if len(start_month) == 7 and start_month <= end_month:
                months: list[str] = []
                y, m = int(start_month[:4]), int(start_month[5:7])
                ey, em = int(end_month[:4]), int(end_month[5:7])
                while (y, m) <= (ey, em):
                    months.append(f"{y:04d}-{m:02d}")
                    m += 1
                    if m > 12:
                        m = 1
                        y += 1

                returns_by_month: dict[str, Decimal] = defaultdict(Decimal)
                interest_by_month: dict[str, Decimal] = defaultdict(Decimal)
                for mv in row.get("movements") or []:
                    m_key = str(mv.get("effective_date") or "")[:7]
                    if len(m_key) != 7:
                        continue
                    ftype = mv.get("flow_type")
                    amt = decimal(mv.get("amount"))
                    if ftype == "capital_return":
                        returns_by_month[m_key] += amt
                    elif ftype in {"interest", "dividend"}:
                        interest_by_month[m_key] += amt

                for idx, month_key in enumerate(months):
                    cap = decimal(live_capital_for_month(row, month_key))
                    # Principal inflow/outflow + interest paid out as cash distribution
                    cf = ZERO
                    if idx == 0:
                        cf += initial
                    cf -= returns_by_month.get(month_key, ZERO)
                    cf -= interest_by_month.get(month_key, ZERO)
                    pt_date = self.today if month_key == end_month else _month_end_date(month_key)
                    points.append(TimedPoint(date=pt_date, value=cap, cashflow=cf))

            self._leaves.append(
                AssetLeaf(
                    leaf_key=f"project:{proj_id}",
                    engine=ENGINE_CASHFLOW,
                    label=str(row.get("name") or ""),
                    sublabel=self._section_name(sec_id) or str(row.get("platform") or ""),
                    section_id=sec_id,
                    section_name=self._section_name(sec_id),
                    account_id=None,
                    account_name="",
                    instrument_id=None,
                    instrument_name="",
                    project_id=proj_id,
                    manual_asset_id=None,
                    kind="cashflow_project",
                    asset_class=str(row.get("asset_class") or "Crowdfunding"),
                    currency=self.base_currency,
                    provider=str(row.get("platform") or ""),
                    current_value=current_val,
                    invested_capital=initial,
                    unrealized_pnl=None,
                    realized_pnl=None,
                    total_pnl=net_profit,
                    supports_history=bool(points),
                    is_open=current_val > ZERO,
                    monthly_points=tuple(points),
                )
            )

    def _load_manual_leaves(self) -> None:
        assets: list[ManualAsset] = summary_manual_assets_for_workspace(self.workspace)
        for asset in sorted(assets, key=lambda item: (item.name.lower(), str(item.pk))):
            asset_id = str(asset.pk)
            try:
                rate = self.fx.conversion(
                    asset.workspace,
                    asset.currency,
                    asset.valued_at or self.today,
                ).rate
            except CurrencyConversionError:
                rate = Decimal("1")
            val = decimal(asset.value) * rate
            currency = _canonical_currency(asset.currency, self.base_currency)
            self._leaves.append(
                AssetLeaf(
                    leaf_key=f"manual_asset:{asset_id}",
                    engine=ENGINE_MANUAL,
                    label=asset.name,
                    sublabel=asset.asset_class or provider_name(asset),
                    section_id=None,
                    section_name="",
                    account_id=None,
                    account_name="",
                    instrument_id=None,
                    instrument_name="",
                    project_id=None,
                    manual_asset_id=asset_id,
                    kind="manual_asset",
                    asset_class=asset.asset_class or "Manual",
                    currency=currency,
                    provider=provider_name(asset),
                    current_value=val,
                    invested_capital=None,
                    unrealized_pnl=None,
                    realized_pnl=None,
                    total_pnl=None,
                    supports_history=False,
                    is_open=val > ZERO,
                    monthly_points=(),
                )
            )

    def catalog_assets(self) -> dict[str, Any]:
        """Return selectable assets tree & flat instrument/manual/project catalogs."""
        self.ensure_loaded()
        sections_payload: list[dict[str, Any]] = []
        accounts_by_section: dict[str | None, list[Account]] = defaultdict(list)
        for acc_id, account in self._accounts_by_id.items():
            accounts_by_section[self._account_section_map.get(acc_id)].append(account)

        positions_by_account: dict[str, list[AssetLeaf]] = defaultdict(list)
        projects_by_section: dict[str | None, list[AssetLeaf]] = defaultdict(list)
        manual_assets: list[dict[str, Any]] = []
        instruments_agg: dict[str, dict[str, Any]] = {}

        for leaf in self._leaves:
            if leaf.engine == ENGINE_TRADED and leaf.account_id and leaf.instrument_id:
                positions_by_account[leaf.account_id].append(leaf)
                entry = instruments_agg.setdefault(
                    leaf.instrument_id,
                    {
                        "id": leaf.instrument_id,
                        "name": leaf.instrument_name,
                        "kind": leaf.kind,
                        "asset_class": leaf.asset_class,
                        "currency": leaf.currency,
                        "current_value": ZERO,
                        "account_count": 0,
                        "is_open": False,
                    },
                )
                entry["current_value"] += leaf.current_value
                entry["account_count"] += 1
                entry["is_open"] = bool(entry["is_open"] or leaf.is_open)
            elif leaf.engine == ENGINE_CASHFLOW and leaf.project_id:
                projects_by_section[leaf.section_id].append(leaf)
            elif leaf.engine == ENGINE_MANUAL and leaf.manual_asset_id:
                manual_assets.append(
                    {
                        "id": leaf.manual_asset_id,
                        "name": leaf.label,
                        "asset_class": leaf.asset_class,
                        "currency": leaf.currency,
                        "provider": leaf.provider,
                        "current_value": number(leaf.current_value),
                    }
                )

        def account_payload(account: Account) -> dict[str, Any]:
            acc_id = str(account.pk)
            if account.tracking_mode == Account.TrackingMode.BALANCE:
                leaf = self._leaves_by_key.get(f"balance_account:{acc_id}")
                val = leaf.current_value if leaf else ZERO
                positions: list[dict[str, Any]] = []
            else:
                pos_leaves = positions_by_account.get(acc_id, [])
                val = sum((item.current_value for item in pos_leaves), ZERO)
                positions = [
                    {
                        "account_id": acc_id,
                        "instrument_id": item.instrument_id,
                        "name": item.instrument_name,
                        "kind": item.kind,
                        "currency": item.currency,
                        "current_value": number(item.current_value),
                        "is_open": item.is_open,
                    }
                    for item in pos_leaves
                ]
            return {
                "id": acc_id,
                "name": account.name,
                "tracking_mode": account.tracking_mode,
                "currency": _canonical_currency(account.currency, self.base_currency),
                "provider": provider_name(account),
                "current_value": number(val),
                "positions": positions,
            }

        for section in self._sections:
            sec_id = str(section.pk)
            sec_accounts = sorted(
                accounts_by_section.get(sec_id, []),
                key=lambda item: (item.name.lower(), str(item.pk)),
            )
            sec_projects = projects_by_section.get(sec_id, [])
            sections_payload.append(
                {
                    "id": sec_id,
                    "name": section.name,
                    "engine": section.engine,
                    "icon": section.icon,
                    "color": section.color,
                    "accounts": [account_payload(acc) for acc in sec_accounts],
                    "projects": [
                        {
                            "id": item.project_id,
                            "name": item.label,
                            "provider": item.provider,
                            "current_value": number(item.current_value),
                            "is_open": item.is_open,
                        }
                        for item in sec_projects
                    ],
                }
            )

        # Include unplaced accounts/projects if any exist
        unplaced_accs = accounts_by_section.get(None, [])
        unplaced_projs = projects_by_section.get(None, [])
        if unplaced_accs or unplaced_projs:
            sections_payload.append(
                {
                    "id": None,
                    "name": "",
                    "engine": SectionEngine.BALANCE_ACCOUNTS,
                    "icon": "layers",
                    "color": "",
                    "accounts": [account_payload(acc) for acc in unplaced_accs],
                    "projects": [
                        {
                            "id": item.project_id,
                            "name": item.label,
                            "provider": item.provider,
                            "current_value": number(item.current_value),
                            "is_open": item.is_open,
                        }
                        for item in unplaced_projs
                    ],
                }
            )

        instruments_payload = [
            {
                "id": item["id"],
                "name": item["name"],
                "kind": item["kind"],
                "asset_class": item["asset_class"],
                "currency": item["currency"],
                "current_value": number(item["current_value"]),
                "account_count": item["account_count"],
                "is_open": item["is_open"],
            }
            for item in sorted(
                instruments_agg.values(),
                key=lambda entry: (-float(entry["current_value"]), str(entry["name"]).lower()),
            )
        ]

        asset_classes = sorted({leaf.asset_class for leaf in self._leaves if leaf.asset_class})
        currencies = sorted({leaf.currency for leaf in self._leaves if leaf.currency})
        kinds = sorted({leaf.kind for leaf in self._leaves if leaf.kind})

        return {
            "sections": sections_payload,
            "instruments": instruments_payload,
            "manual_assets": manual_assets,
            "available_filters": {
                "asset_classes": asset_classes,
                "currencies": currencies,
                "kinds": kinds,
            },
        }

    def resolve_scope(self, scope: dict[str, Any]) -> tuple[list[AssetLeaf], int]:
        """Resolve mixed-granularity scope into deduplicated canonical leaves."""
        self.ensure_loaded()
        sec_ids = {str(item) for item in (scope.get("sections") or [])}
        acc_ids = {str(item) for item in (scope.get("accounts") or [])}
        inst_ids = {str(item) for item in (scope.get("instruments") or [])}
        pos_refs = {
            (str(item["account_id"]), str(item["instrument_id"]))
            for item in (scope.get("positions") or [])
        }
        proj_ids = {str(item) for item in (scope.get("projects") or [])}
        manual_ids = {str(item) for item in (scope.get("manual_assets") or [])}
        filters = scope.get("filters") or {}
        f_classes = {str(x).strip().lower() for x in (filters.get("asset_classes") or []) if x}
        f_currencies = {str(x).strip().upper() for x in (filters.get("currencies") or []) if x}
        f_kinds = {str(x).strip().lower() for x in (filters.get("kinds") or []) if x}

        has_explicit = bool(sec_ids or acc_ids or inst_ids or pos_refs or proj_ids or manual_ids)
        ignored = 0

        if has_explicit:
            valid_sections = set(self._sections_by_id)
            valid_accounts = set(self._accounts_by_id)
            valid_instruments = {
                leaf.instrument_id for leaf in self._leaves if leaf.instrument_id is not None
            }
            valid_positions = {
                (leaf.account_id, leaf.instrument_id)
                for leaf in self._leaves
                if leaf.account_id is not None and leaf.instrument_id is not None
            }
            valid_projects = {
                leaf.project_id for leaf in self._leaves if leaf.project_id is not None
            }
            valid_manuals = {
                leaf.manual_asset_id for leaf in self._leaves if leaf.manual_asset_id is not None
            }
            ignored += len(sec_ids - valid_sections)
            ignored += len(acc_ids - valid_accounts)
            ignored += len(inst_ids - valid_instruments)
            ignored += len(pos_refs - valid_positions)
            ignored += len(proj_ids - valid_projects)
            ignored += len(manual_ids - valid_manuals)

        selected: list[AssetLeaf] = []
        seen_keys: set[str] = set()
        for leaf in self._leaves:
            if has_explicit:
                matched = (
                    (leaf.section_id is not None and leaf.section_id in sec_ids)
                    or (leaf.account_id is not None and leaf.account_id in acc_ids)
                    or (leaf.instrument_id is not None and leaf.instrument_id in inst_ids)
                    or (
                        leaf.account_id is not None
                        and leaf.instrument_id is not None
                        and (leaf.account_id, leaf.instrument_id) in pos_refs
                    )
                    or (leaf.project_id is not None and leaf.project_id in proj_ids)
                    or (leaf.manual_asset_id is not None and leaf.manual_asset_id in manual_ids)
                )
                if not matched:
                    continue
            if f_classes and leaf.asset_class.lower() not in f_classes:
                continue
            if f_currencies and leaf.currency.upper() not in f_currencies:
                continue
            if f_kinds and leaf.kind.lower() not in f_kinds:
                continue
            if leaf.leaf_key not in seen_keys:
                seen_keys.add(leaf.leaf_key)
                selected.append(leaf)
        return selected, ignored

    def _group_leaves(
        self, leaves: list[AssetLeaf], grouping: str
    ) -> list[tuple[str, str, list[AssetLeaf]]]:
        if grouping == "total":
            return [("total", "total", leaves)] if leaves else []

        buckets: dict[str, list[AssetLeaf]] = defaultdict(list)
        labels: dict[str, str] = {}
        for leaf in leaves:
            if grouping == "position":
                key, label = leaf.leaf_key, leaf.label
            elif grouping == "instrument":
                if leaf.instrument_id:
                    key, label = f"instrument:{leaf.instrument_id}", leaf.instrument_name
                else:
                    key, label = leaf.leaf_key, leaf.label
            elif grouping == "account":
                if leaf.account_id:
                    key, label = f"account:{leaf.account_id}", leaf.account_name
                else:
                    key, label = leaf.leaf_key, leaf.label
            elif grouping == "section":
                key = f"section:{leaf.section_id or 'unassigned'}"
                label = leaf.section_name or "Unassigned"
            elif grouping == "asset_class":
                key = f"class:{leaf.asset_class.lower() or 'other'}"
                label = leaf.asset_class or "Other"
            elif grouping == "currency":
                key = f"currency:{leaf.currency}"
                label = leaf.currency
            elif grouping == "provider":
                key = f"provider:{(leaf.provider or 'other').lower()}"
                label = leaf.provider or "Other"
            else:
                key, label = leaf.leaf_key, leaf.label
            buckets[key].append(leaf)
            labels[key] = label

        return [(key, labels[key], items) for key, items in buckets.items()]

    def _group_series(
        self,
        leaves: list[AssetLeaf],
        *,
        granularity: str,
        start_date: date | None,
        end_date: date,
    ) -> tuple[list[TimedPoint], dict[date, Decimal], dict[date, Decimal]]:
        """Build valuation, invested, and pnl series for a group of leaves."""
        history_leaves = [leaf for leaf in leaves if leaf.supports_history]
        if not history_leaves:
            return [], {}, {}

        if granularity == "day" and all(leaf.engine == ENGINE_TRADED for leaf in history_leaves):
            daily_points, invested_map, pnl_map = self._daily_traded_group_series(
                history_leaves, start_date=start_date, end_date=end_date
            )
            if daily_points:
                return daily_points, invested_map, pnl_map

        # Monthly aggregation across all engines
        value_by_date: dict[date, Decimal] = defaultdict(Decimal)
        cf_by_date: dict[date, Decimal] = defaultdict(Decimal)
        points_by_leaf = [self._leaf_monthly_points(leaf) for leaf in history_leaves]
        all_dates = sorted({pt.date for pts in points_by_leaf for pt in pts})
        if not all_dates:
            return [], {}, {}

        for leaf_pts in points_by_leaf:
            pt_map = {pt.date: pt for pt in leaf_pts}
            last_val = ZERO
            for d in all_dates:
                pt = pt_map.get(d)
                if pt is not None:
                    last_val = pt.value
                    cf_by_date[d] += pt.cashflow
                value_by_date[d] += last_val

        # Also handle cross-account fund transfer pairing when multiple traded leaves are grouped
        full_points: list[TimedPoint] = []
        cum_invested = ZERO
        invested_map_m: dict[date, Decimal] = {}
        pnl_map_m: dict[date, Decimal] = {}
        for d in all_dates:
            val = value_by_date[d]
            cf = cf_by_date[d]
            if not full_points and val <= ZERO and cf == ZERO:
                continue
            if not full_points and cf == ZERO and val > ZERO:
                cum_invested = val
            else:
                cum_invested += cf
            full_points.append(TimedPoint(date=d, value=val, cashflow=cf))
            invested_map_m[d] = cum_invested
            pnl_map_m[d] = val - cum_invested

        if start_date is not None:
            filtered = [pt for pt in full_points if start_date <= pt.date <= end_date]
            # Anchor start with the last point before start_date so window returns stay accurate.
            before = [pt for pt in full_points if pt.date < start_date]
            if before and (not filtered or filtered[0].date > start_date):
                anchor = TimedPoint(date=before[-1].date, value=before[-1].value, cashflow=ZERO)
                filtered = [anchor, *filtered]
            return filtered, invested_map_m, pnl_map_m

        filtered = [pt for pt in full_points if pt.date <= end_date]
        return filtered, invested_map_m, pnl_map_m

    def _daily_traded_group_series(
        self,
        leaves: list[AssetLeaf],
        *,
        start_date: date | None,
        end_date: date,
    ) -> tuple[list[TimedPoint], dict[date, Decimal], dict[date, Decimal]]:
        required: list[tuple[UUID, date | None]] = []
        for leaf in leaves:
            if not leaf.instrument_id:
                continue
            earliest_tx: date | None = None
            for tx_row in leaf.raw_txs:
                raw_d = str(tx_row.get("fecha_operacion") or "")[:10]
                if len(raw_d) == 10:
                    d_obj = date.fromisoformat(raw_d)
                    if earliest_tx is None or d_obj < earliest_tx:
                        earliest_tx = d_obj
            req_start = (
                max(start_date, earliest_tx)
                if (start_date is not None and earliest_tx is not None)
                else (start_date or earliest_tx)
            )
            required.append((UUID(leaf.instrument_id), req_start))
        self._ensure_daily_prices_loaded(required_instruments=required, end_date=end_date)

        by_calc_kind: dict[str, list[AssetLeaf]] = defaultdict(list)
        for leaf in leaves:
            by_calc_kind[leaf.calc_kind].append(leaf)

        kind_maps: list[dict[date, tuple[Decimal, Decimal, Decimal]]] = []
        all_dates_set: set[date] = set()

        start_str = start_date.isoformat() if start_date else None
        end_str = end_date.isoformat()

        for calc_kind, kind_leaves in by_calc_kind.items():
            tx_records = [row for leaf in kind_leaves for row in leaf.raw_txs]
            histories: dict[str, dict[str, Decimal]] = {}
            for leaf in kind_leaves:
                if not leaf.instrument_id:
                    continue
                inst_uuid = UUID(leaf.instrument_id)
                series = self._daily_prices_by_instrument.get(inst_uuid)
                if series:
                    histories[leaf.instrument_identity] = dict(series)
            if not histories:
                continue

            valuations = investment_performance_valuations(
                tx_records,
                histories,
                kind=calc_kind,
                splits=self._splits_by_kind.get(calc_kind, []),
                timeline_start=start_str,
                timeline_end=end_str,
            )
            if not valuations:
                continue
            k_map: dict[date, tuple[Decimal, Decimal, Decimal]] = {}
            for item in valuations:
                d = date.fromisoformat(item.date)
                k_map[d] = (item.value, item.net_invested, item.pnl)
                all_dates_set.add(d)
            kind_maps.append(k_map)

        if not kind_maps:
            return [], {}, {}

        # Carry forward each kind across the union of dates so market holidays in
        # one asset kind never drop its valuation to zero.
        ordered_dates = sorted(all_dates_set)
        val_by_date: dict[date, Decimal] = defaultdict(Decimal)
        inv_by_date: dict[date, Decimal] = defaultdict(Decimal)
        pnl_by_date: dict[date, Decimal] = defaultdict(Decimal)

        for k_map in kind_maps:
            last_val = ZERO
            last_inv = ZERO
            last_pnl = ZERO
            for d in ordered_dates:
                entry = k_map.get(d)
                if entry is not None:
                    last_val, last_inv, last_pnl = entry
                val_by_date[d] += last_val
                inv_by_date[d] += last_inv
                pnl_by_date[d] += last_pnl

        points: list[TimedPoint] = []
        prev_inv = ZERO
        for idx, d in enumerate(ordered_dates):
            inv = inv_by_date[d]
            cf = ZERO if idx == 0 else (inv - prev_inv)
            points.append(TimedPoint(date=d, value=val_by_date[d], cashflow=cf))
            prev_inv = inv
        return points, dict(inv_by_date), dict(pnl_by_date)

    def _effective_granularity(
        self,
        leaves: list[AssetLeaf],
        requested: str,
        notices: list[str],
    ) -> str:
        history_leaves = [leaf for leaf in leaves if leaf.supports_history]
        if not history_leaves:
            return "snapshot"

        all_traded = all(leaf.engine == ENGINE_TRADED for leaf in history_leaves)
        has_daily = False
        if all_traded:
            self._ensure_daily_prices_loaded()
            has_daily = any(
                leaf.instrument_id is not None
                and UUID(leaf.instrument_id) in self._daily_prices_by_instrument
                for leaf in history_leaves
            )

        if requested == "day":
            if all_traded and has_daily:
                return "day"
            notices.append("granularity_downgraded_to_month")
            return "month"
        if requested == "month":
            return "month"
        return "day" if (all_traded and has_daily) else "month"

    def _load_benchmarks(
        self,
        refs: list[str],
        *,
        start_date: date | None,
        end_date: date,
        currency_mode: str,
        notices: list[str],
    ) -> list[tuple[BenchmarkSpec, list[tuple[date, Decimal]]]]:
        loaded: list[tuple[BenchmarkSpec, list[tuple[date, Decimal]]]] = []
        seen: set[str] = set()
        for raw_ref in refs:
            ref = str(raw_ref or "").strip()
            if not ref or ref in seen:
                continue
            seen.add(ref)
            cache_key = (ref, start_date, end_date, currency_mode)
            if cache_key in self._benchmark_cache:
                spec, prices = self._benchmark_cache[cache_key]
            else:
                spec = resolve_benchmark_ref(self.workspace, ref)
                prices = (
                    fetch_benchmark_prices(
                        spec,
                        workspace=self.workspace,
                        fx=self.fx,
                        start_date=start_date,
                        end_date=end_date,
                        currency_mode=currency_mode,
                    )
                    if spec is not None
                    else []
                )
                self._benchmark_cache[cache_key] = (spec, prices)
            if spec is None or len(prices) < 2:
                notices.append("benchmark_data_unavailable")
                continue
            loaded.append((spec, prices))
        return loaded

    def _benchmark_timed_points(
        self,
        prices: list[tuple[date, Decimal]],
        *,
        granularity: str,
        align_start: date | None,
        end_date: date,
    ) -> list[TimedPoint]:
        filtered = [
            (d, px)
            for d, px in prices
            if (align_start is None or d >= align_start) and d <= end_date
        ]
        if align_start is not None:
            before = [(d, px) for d, px in prices if d < align_start]
            if before and (not filtered or filtered[0][0] > align_start):
                filtered = [before[-1], *filtered]
        if not filtered:
            return []
        if granularity == "month":
            month_ends: dict[str, tuple[date, Decimal]] = {}
            for d, px in filtered:
                month_ends[d.isoformat()[:7]] = (d, px)
            filtered = [month_ends[k] for k in sorted(month_ends)]
        return [TimedPoint(date=d, value=px, cashflow=ZERO) for d, px in filtered]

    def _compute_group_metrics(
        self,
        leaves: list[AssetLeaf],
        *,
        scope_total_value: Decimal,
        granularity: str,
        start_date: date | None,
        end_date: date,
        risk_free_rate: Decimal,
        needed_metrics: set[str],
        primary_benchmark_twr: list[TwrPoint] | None = None,
    ) -> dict[str, float | None]:
        current_value = sum((leaf.current_value for leaf in leaves), ZERO)
        invested_items = [
            leaf.invested_capital for leaf in leaves if leaf.invested_capital is not None
        ]
        invested_capital = sum(invested_items, ZERO) if invested_items else None

        unrealized_items = [
            leaf.unrealized_pnl for leaf in leaves if leaf.unrealized_pnl is not None
        ]
        unrealized_pnl = sum(unrealized_items, ZERO) if unrealized_items else None

        realized_items = [leaf.realized_pnl for leaf in leaves if leaf.realized_pnl is not None]
        realized_pnl = sum(realized_items, ZERO) if realized_items else None

        pnl_items = [leaf.total_pnl for leaf in leaves if leaf.total_pnl is not None]
        total_pnl = sum(pnl_items, ZERO) if pnl_items else None

        total_return_pct: Decimal | None = None
        if total_pnl is not None and invested_capital is not None and invested_capital > ZERO:
            total_return_pct = total_pnl / invested_capital

        weight_scope = current_value / scope_total_value if scope_total_value > ZERO else ZERO
        weight_nw = current_value / self._total_net_worth if self._total_net_worth > ZERO else ZERO

        summary: SeriesMetricsSummary | None = None
        relative: RelativeMetricsSummary | None = None
        trailing_values: dict[str, float | None] = {}
        needs_series = any(
            METRICS_BY_KEY[key].requires_history for key in needed_metrics if key in METRICS_BY_KEY
        )
        needs_relative = any(
            METRICS_BY_KEY[key].requires_benchmark
            for key in needed_metrics
            if key in METRICS_BY_KEY
        )
        trailing_requested = [key for key in needed_metrics if key in TRAILING_CAGR_YEARS]
        if (needs_series or needs_relative) and any(leaf.supports_history for leaf in leaves):
            pts, _inv, _pnl = self._group_series(
                leaves,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
            )
            if pts:
                summary = summarize_series_metrics(
                    pts,
                    granularity=granularity,
                    risk_free_rate=risk_free_rate,
                )
                if needs_relative and primary_benchmark_twr:
                    relative = calculate_relative_metrics(
                        summary.twr_series,
                        primary_benchmark_twr,
                        granularity=granularity,
                    )

            if trailing_requested:
                max_years = max(TRAILING_CAGR_YEARS[key] for key in trailing_requested)
                trailing_start = _trailing_fetch_start(end_date, max_years)
                if start_date is None or start_date <= trailing_start:
                    trailing_twr = summary.twr_series if summary else []
                else:
                    trailing_pts, _t_inv, _t_pnl = self._group_series(
                        leaves,
                        granularity=granularity,
                        start_date=trailing_start,
                        end_date=end_date,
                    )
                    trailing_twr = calculate_twr_series(trailing_pts) if trailing_pts else []
                for key in trailing_requested:
                    val = calculate_trailing_annualized_return(
                        trailing_twr,
                        years=TRAILING_CAGR_YEARS[key],
                        granularity=granularity,
                        as_of=end_date,
                    )
                    trailing_values[key] = _dec_or_none(val)

        raw: dict[str, float | None] = {
            "current_value": _currency_or_none(current_value),
            "invested_capital": _currency_or_none(invested_capital),
            "unrealized_pnl": _currency_or_none(unrealized_pnl),
            "realized_pnl": _currency_or_none(realized_pnl),
            "total_pnl": _currency_or_none(total_pnl),
            "total_return_pct": _dec_or_none(total_return_pct),
            "weight_in_scope": _dec_or_none(weight_scope),
            "weight_in_net_worth": _dec_or_none(weight_nw),
            "net_contributions": _currency_or_none(summary.net_contributions) if summary else None,
            "twr": _dec_or_none(summary.twr) if summary else None,
            "cagr": _dec_or_none(summary.cagr) if summary else None,
            "cagr_1y": trailing_values.get("cagr_1y"),
            "cagr_2y": trailing_values.get("cagr_2y"),
            "cagr_3y": trailing_values.get("cagr_3y"),
            "mwr_xirr": _dec_or_none(summary.mwr_xirr) if summary else None,
            "max_drawdown": _dec_or_none(summary.max_drawdown) if summary else None,
            "current_drawdown": _dec_or_none(summary.current_drawdown) if summary else None,
            "annualized_volatility": (
                _dec_or_none(summary.annualized_volatility) if summary else None
            ),
            "sharpe_simple": _ratio_or_none(summary.sharpe_simple) if summary else None,
            "best_month": _dec_or_none(summary.best_month) if summary else None,
            "worst_month": _dec_or_none(summary.worst_month) if summary else None,
            "positive_months_pct": _dec_or_none(summary.positive_months_pct) if summary else None,
            "excess_return": _dec_or_none(relative.excess_return) if relative else None,
            "beta": _ratio_or_none(relative.beta) if relative else None,
            "correlation": _ratio_or_none(relative.correlation) if relative else None,
            "tracking_error": _dec_or_none(relative.tracking_error) if relative else None,
            "information_ratio": _ratio_or_none(relative.information_ratio) if relative else None,
        }
        return {key: raw.get(key) for key in needed_metrics}

    def execute(self, definition: dict[str, Any]) -> dict[str, Any]:
        """Execute a validated widget definition and return structured chart/table data."""
        self.ensure_loaded()
        widget_type = str(definition["widget_type"])
        scope = definition.get("scope") or {}
        timeframe = definition.get("timeframe") or {}
        grouping = str(scope.get("grouping") or "instrument")
        risk_free = decimal(definition.get("risk_free_rate") or 0)
        benchmark_refs = list(definition.get("benchmarks") or [])
        benchmark_currency_mode = str(definition.get("benchmark_currency_mode") or "base")

        leaves, ignored = self.resolve_scope(scope)
        start_date, end_date = _resolve_timeframe_bounds(timeframe, today=self.today)
        notices: list[str] = []
        if ignored > 0:
            notices.append("some_references_unavailable")

        granularity = self._effective_granularity(
            leaves, str(timeframe.get("granularity") or "auto"), notices
        )
        if granularity == "snapshot" and benchmark_refs:
            granularity = (
                "day" if str(timeframe.get("granularity") or "auto") != "month" else "month"
            )

        requested_metrics = set(definition.get("metrics") or [])
        trailing_max_years = max(
            (TRAILING_CAGR_YEARS[m] for m in requested_metrics if m in TRAILING_CAGR_YEARS),
            default=0,
        )
        benchmark_start = start_date
        if trailing_max_years > 0 and benchmark_start is not None:
            benchmark_start = min(
                benchmark_start,
                _trailing_fetch_start(end_date, trailing_max_years),
            )

        benchmarks = (
            self._load_benchmarks(
                benchmark_refs,
                start_date=benchmark_start,
                end_date=end_date,
                currency_mode=benchmark_currency_mode,
                notices=notices,
            )
            if benchmark_refs and widget_type != AnalyticsWidget.WidgetType.BREAKDOWN
            else []
        )
        scope_total_value = sum((leaf.current_value for leaf in leaves), ZERO)

        if widget_type == AnalyticsWidget.WidgetType.TIME_SERIES:
            data = self._execute_time_series(
                definition,
                leaves,
                benchmarks=benchmarks,
                grouping=grouping,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                notices=notices,
            )
        elif widget_type == AnalyticsWidget.WidgetType.BREAKDOWN:
            data = self._execute_breakdown(definition, leaves, grouping=grouping)
        elif widget_type == AnalyticsWidget.WidgetType.KPI:
            data = self._execute_kpi(
                definition,
                leaves,
                benchmarks=benchmarks,
                scope_total_value=scope_total_value,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                risk_free_rate=risk_free,
            )
        else:
            data = self._execute_table(
                definition,
                leaves,
                benchmarks=benchmarks,
                grouping=grouping,
                scope_total_value=scope_total_value,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                risk_free_rate=risk_free,
            )

        return {
            "widget_type": widget_type,
            "base_currency": self.base_currency,
            "effective_granularity": granularity,
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat(),
            "matched_assets": len(leaves),
            "ignored_references": ignored,
            "notices": list(dict.fromkeys(notices)),
            "data": data,
        }

    def _execute_time_series(
        self,
        definition: dict[str, Any],
        leaves: list[AssetLeaf],
        *,
        benchmarks: list[tuple[BenchmarkSpec, list[tuple[date, Decimal]]]],
        grouping: str,
        granularity: str,
        start_date: date | None,
        end_date: date,
        notices: list[str],
    ) -> dict[str, Any]:
        series_metric = str(definition.get("series_metric") or "value")
        compare_invested = bool(definition.get("compare_invested", False))
        compare_benchmark_pme = bool(definition.get("compare_benchmark_pme", True))
        chart_style = str(definition.get("chart_style") or "line")

        if any(not leaf.supports_history for leaf in leaves):
            notices.append("manual_assets_excluded_from_series")

        groups = self._group_leaves(leaves, grouping)
        series_list: list[dict[str, Any]] = []
        total_portfolio_points: list[TimedPoint] | None = None
        earliest_series_date: date | None = None

        for key, label, group_leaves in groups:
            pts, inv_map, pnl_map = self._group_series(
                group_leaves,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
            )
            if not pts:
                continue
            if grouping == "total":
                total_portfolio_points = pts
            if earliest_series_date is None or pts[0].date < earliest_series_date:
                earliest_series_date = pts[0].date

            if series_metric in {"twr_index", "drawdown"}:
                summary = summarize_series_metrics(pts, granularity=granularity)
                output_points = [
                    {
                        "date": item.date.isoformat(),
                        "value": round(
                            float(
                                item.wealth_index if series_metric == "twr_index" else item.drawdown
                            ),
                            4 if series_metric == "twr_index" else 6,
                        ),
                    }
                    for item in summary.twr_series
                ]
            elif series_metric == "monthly_variation":
                month_ends: dict[str, tuple[date, Decimal, Decimal]] = {}
                for pt in pts:
                    m_key = pt.date.isoformat()[:7]
                    prev = month_ends.get(m_key)
                    cf_sum = (prev[2] if prev else ZERO) + pt.cashflow
                    month_ends[m_key] = (pt.date, pt.value, cf_sum)
                ordered_m = sorted(month_ends.items(), key=lambda item: item[0])
                output_points = []
                prev_val: Decimal | None = None
                for _m_key, (d, val, cf_sum) in ordered_m:
                    if prev_val is None:
                        prev_val = val
                        continue
                    variation = val - prev_val - cf_sum
                    output_points.append(
                        {"date": d.isoformat(), "value": round(float(variation), 2)}
                    )
                    prev_val = val
            elif series_metric == "invested":
                output_points = [
                    {
                        "date": pt.date.isoformat(),
                        "value": round(float(inv_map.get(pt.date, ZERO)), 2),
                    }
                    for pt in pts
                ]
            elif series_metric == "pnl":
                output_points = [
                    {
                        "date": pt.date.isoformat(),
                        "value": round(float(pnl_map.get(pt.date, ZERO)), 2),
                    }
                    for pt in pts
                ]
            else:
                output_points = [
                    {"date": pt.date.isoformat(), "value": round(float(pt.value), 2)} for pt in pts
                ]

            if not output_points:
                continue
            series_list.append(
                {
                    "key": key,
                    "label": label,
                    "metric": series_metric,
                    "points": output_points,
                }
            )
            if compare_invested and series_metric == "value" and grouping == "total":
                series_list.append(
                    {
                        "key": f"{key}:invested",
                        "label": "invested",
                        "metric": "invested",
                        "dashed": True,
                        "points": [
                            {
                                "date": pt.date.isoformat(),
                                "value": round(float(inv_map.get(pt.date, ZERO)), 2),
                            }
                            for pt in pts
                        ],
                    }
                )

        # Append reference benchmarks (Base 100, Drawdown, or cash-flow-matched PME Mirror)
        if benchmarks:
            align_start = earliest_series_date or start_date
            pme_source_pts = total_portfolio_points
            if pme_source_pts is None and leaves and series_metric in {"value", "pnl"}:
                pme_source_pts, _, _ = self._group_series(
                    leaves,
                    granularity=granularity,
                    start_date=start_date,
                    end_date=end_date,
                )

            for spec, bench_prices in benchmarks:
                if series_metric in {"twr_index", "drawdown"}:
                    b_pts = self._benchmark_timed_points(
                        bench_prices,
                        granularity=granularity,
                        align_start=align_start,
                        end_date=end_date,
                    )
                    if len(b_pts) < 2:
                        continue
                    b_summary = summarize_series_metrics(b_pts, granularity=granularity)
                    out_pts = [
                        {
                            "date": item.date.isoformat(),
                            "value": round(
                                float(
                                    item.wealth_index
                                    if series_metric == "twr_index"
                                    else item.drawdown
                                ),
                                4 if series_metric == "twr_index" else 6,
                            ),
                        }
                        for item in b_summary.twr_series
                    ]
                    if out_pts:
                        series_list.append(
                            {
                                "key": f"benchmark:{spec.ref}",
                                "label": spec.name,
                                "metric": series_metric,
                                "dashed": True,
                                "is_benchmark": True,
                                "is_pme": False,
                                "ticker": spec.ticker,
                                "return_type": spec.return_type,
                                "points": out_pts,
                            }
                        )
                elif series_metric in {"value", "pnl"} and compare_benchmark_pme and pme_source_pts:
                    pme_pts = calculate_benchmark_pme_series(pme_source_pts, bench_prices)
                    if not pme_pts:
                        continue
                    out_pts = [
                        {
                            "date": item.date.isoformat(),
                            "value": round(
                                float(item.value if series_metric == "value" else item.pnl), 2
                            ),
                        }
                        for item in pme_pts
                    ]
                    series_list.append(
                        {
                            "key": f"benchmark_pme:{spec.ref}",
                            "label": spec.name,
                            "metric": series_metric,
                            "dashed": True,
                            "is_benchmark": True,
                            "is_pme": True,
                            "ticker": spec.ticker,
                            "return_type": spec.return_type,
                            "points": out_pts,
                        }
                    )

        unit = (
            "index"
            if series_metric == "twr_index"
            else "percent"
            if series_metric == "drawdown"
            else "currency"
        )
        return {
            "series_metric": series_metric,
            "chart_style": chart_style,
            "unit": unit,
            "series": series_list,
        }

    def _execute_breakdown(
        self,
        definition: dict[str, Any],
        leaves: list[AssetLeaf],
        *,
        grouping: str,
    ) -> dict[str, Any]:
        metric = str(definition.get("breakdown_metric") or "current_value")
        chart_style = str(definition.get("chart_style") or "donut")
        effective_grouping = "asset_class" if grouping == "total" else grouping
        groups = self._group_leaves(leaves, effective_grouping)

        raw_items: list[tuple[str, str, Decimal, int]] = []
        for key, label, group_leaves in groups:
            if metric == "invested_capital":
                val = sum(
                    (leaf.invested_capital or ZERO for leaf in group_leaves),
                    ZERO,
                )
            else:
                val = sum((leaf.current_value for leaf in group_leaves), ZERO)
            if val > ZERO:
                raw_items.append((key, label, val, len(group_leaves)))

        raw_items.sort(key=lambda item: (-item[2], item[1].lower()))
        total = sum((item[2] for item in raw_items), ZERO)
        items = [
            {
                "key": key,
                "label": label,
                "value": round(float(val), 2),
                "share": round(float(val / total), 6) if total > ZERO else 0.0,
                "count": count,
            }
            for key, label, val, count in raw_items
        ]
        return {
            "metric": metric,
            "chart_style": chart_style,
            "total": round(float(total), 2),
            "items": items,
        }

    def _benchmark_summary_row(
        self,
        spec: BenchmarkSpec,
        prices: list[tuple[date, Decimal]],
        *,
        granularity: str,
        start_date: date | None,
        end_date: date,
        risk_free_rate: Decimal,
        metric_set: set[str],
    ) -> tuple[dict[str, Any], list[TwrPoint]]:
        b_pts = self._benchmark_timed_points(
            prices,
            granularity=granularity,
            align_start=start_date,
            end_date=end_date,
        )
        summary = (
            summarize_series_metrics(
                b_pts,
                granularity=granularity,
                risk_free_rate=risk_free_rate,
            )
            if b_pts
            else None
        )
        trailing_values: dict[str, float | None] = {}
        trailing_requested = [key for key in metric_set if key in TRAILING_CAGR_YEARS]
        if trailing_requested:
            max_years = max(TRAILING_CAGR_YEARS[key] for key in trailing_requested)
            trailing_start = _trailing_fetch_start(end_date, max_years)
            if start_date is None or start_date <= trailing_start:
                trailing_twr = summary.twr_series if summary else []
            else:
                b_trailing_pts = self._benchmark_timed_points(
                    prices,
                    granularity=granularity,
                    align_start=trailing_start,
                    end_date=end_date,
                )
                trailing_twr = calculate_twr_series(b_trailing_pts) if b_trailing_pts else []
            for key in trailing_requested:
                val = calculate_trailing_annualized_return(
                    trailing_twr,
                    years=TRAILING_CAGR_YEARS[key],
                    granularity=granularity,
                    as_of=end_date,
                )
                trailing_values[key] = _dec_or_none(val)
        raw: dict[str, float | None] = {
            "twr": _dec_or_none(summary.twr) if summary else None,
            "cagr": _dec_or_none(summary.cagr) if summary else None,
            "cagr_1y": trailing_values.get("cagr_1y"),
            "cagr_2y": trailing_values.get("cagr_2y"),
            "cagr_3y": trailing_values.get("cagr_3y"),
            "max_drawdown": _dec_or_none(summary.max_drawdown) if summary else None,
            "current_drawdown": _dec_or_none(summary.current_drawdown) if summary else None,
            "annualized_volatility": (
                _dec_or_none(summary.annualized_volatility) if summary else None
            ),
            "sharpe_simple": _ratio_or_none(summary.sharpe_simple) if summary else None,
            "best_month": _dec_or_none(summary.best_month) if summary else None,
            "worst_month": _dec_or_none(summary.worst_month) if summary else None,
            "positive_months_pct": _dec_or_none(summary.positive_months_pct) if summary else None,
        }
        row = {
            "key": f"benchmark:{spec.ref}",
            "ref": spec.ref,
            "label": spec.name,
            "ticker": spec.ticker,
            "return_type": spec.return_type,
            "currency": spec.currency,
            "is_benchmark": True,
            "asset_count": 0,
            "metrics": {key: raw.get(key) for key in metric_set},
        }
        return row, (summary.twr_series if summary else [])

    def _execute_kpi(
        self,
        definition: dict[str, Any],
        leaves: list[AssetLeaf],
        *,
        benchmarks: list[tuple[BenchmarkSpec, list[tuple[date, Decimal]]]],
        scope_total_value: Decimal,
        granularity: str,
        start_date: date | None,
        end_date: date,
        risk_free_rate: Decimal,
    ) -> dict[str, Any]:
        requested = list(definition.get("metrics") or []) or [
            "current_value",
            "total_pnl",
            "twr",
            "mwr_xirr",
            "max_drawdown",
            "sharpe_simple",
        ]
        primary_twr: list[TwrPoint] | None = None
        primary_meta: dict[str, Any] | None = None
        if benchmarks:
            primary_spec, primary_prices = benchmarks[0]
            _, primary_twr = self._benchmark_summary_row(
                primary_spec,
                primary_prices,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                risk_free_rate=risk_free_rate,
                metric_set=set(),
            )
            primary_meta = {
                "ref": primary_spec.ref,
                "name": primary_spec.name,
                "ticker": primary_spec.ticker,
            }

        values = self._compute_group_metrics(
            leaves,
            scope_total_value=scope_total_value,
            granularity=granularity,
            start_date=start_date,
            end_date=end_date,
            risk_free_rate=risk_free_rate,
            needed_metrics=set(requested),
            primary_benchmark_twr=primary_twr,
        )
        items = [
            {
                "key": key,
                "unit": METRICS_BY_KEY[key].unit,
                "value": values.get(key),
            }
            for key in requested
            if key in METRICS_BY_KEY
        ]
        return {"items": items, "primary_benchmark": primary_meta}

    def _execute_table(
        self,
        definition: dict[str, Any],
        leaves: list[AssetLeaf],
        *,
        benchmarks: list[tuple[BenchmarkSpec, list[tuple[date, Decimal]]]],
        grouping: str,
        scope_total_value: Decimal,
        granularity: str,
        start_date: date | None,
        end_date: date,
        risk_free_rate: Decimal,
    ) -> dict[str, Any]:
        requested = list(definition.get("metrics") or []) or [
            "current_value",
            "weight_in_scope",
            "total_pnl",
            "twr",
            "mwr_xirr",
            "max_drawdown",
            "annualized_volatility",
        ]
        metric_set = {key for key in requested if key in METRICS_BY_KEY}
        sort_by = str(definition.get("sort_by") or "current_value")
        sort_dir = str(definition.get("sort_dir") or "desc")

        benchmark_rows: list[dict[str, Any]] = []
        primary_twr: list[TwrPoint] | None = None
        primary_meta: dict[str, Any] | None = None
        for idx, (spec, prices) in enumerate(benchmarks):
            b_row, b_twr = self._benchmark_summary_row(
                spec,
                prices,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                risk_free_rate=risk_free_rate,
                metric_set=metric_set,
            )
            benchmark_rows.append(b_row)
            if idx == 0:
                primary_twr = b_twr
                primary_meta = {
                    "ref": spec.ref,
                    "name": spec.name,
                    "ticker": spec.ticker,
                }

        groups = self._group_leaves(leaves, grouping)
        rows: list[dict[str, Any]] = []
        for key, label, group_leaves in groups:
            values = self._compute_group_metrics(
                group_leaves,
                scope_total_value=scope_total_value,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                risk_free_rate=risk_free_rate,
                needed_metrics=metric_set,
                primary_benchmark_twr=primary_twr,
            )
            currencies = sorted({leaf.currency for leaf in group_leaves})
            rows.append(
                {
                    "key": key,
                    "label": label,
                    "asset_count": len(group_leaves),
                    "currency": currencies[0] if len(currencies) == 1 else "MIXED",
                    "metrics": values,
                }
            )

        reverse = sort_dir == "desc"
        if sort_by == "label":
            rows.sort(key=lambda item: str(item["label"]).lower(), reverse=reverse)
        else:
            rows.sort(
                key=lambda item: (
                    item["metrics"].get(sort_by) is None,
                    -(item["metrics"].get(sort_by) or 0.0)
                    if reverse
                    else (item["metrics"].get(sort_by) or 0.0),
                    str(item["label"]).lower(),
                )
            )

        totals = (
            self._compute_group_metrics(
                leaves,
                scope_total_value=scope_total_value,
                granularity=granularity,
                start_date=start_date,
                end_date=end_date,
                risk_free_rate=risk_free_rate,
                needed_metrics=metric_set,
                primary_benchmark_twr=primary_twr,
            )
            if leaves
            else {}
        )
        columns = [
            {"key": key, "unit": METRICS_BY_KEY[key].unit}
            for key in requested
            if key in METRICS_BY_KEY
        ]
        return {
            "columns": columns,
            "rows": rows,
            "totals": totals,
            "benchmark_rows": benchmark_rows,
            "primary_benchmark": primary_meta,
        }
