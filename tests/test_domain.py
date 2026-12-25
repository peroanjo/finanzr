"""Pruebas directas del dominio, sin importar dependencias web ni pandas."""

import random
import unittest
from decimal import Decimal, Inexact, InvalidOperation, localcontext
from unittest.mock import patch
from uuid import UUID

from finanzr.domain.crypto import calculate_crypto_positions
from finanzr.domain.funds import (
    FundPositionAccumulator,
    calculate_fund_positions,
    calculate_fund_realized_pnl,
)
from finanzr.domain.investment_performance import (
    active_performance_assets,
    calculate_investment_performance,
)
from finanzr.domain.investments import monthly_pnl
from finanzr.domain.net_worth import current_total, monthly_history
from finanzr.domain.real_estate import live_capital, live_capital_for_month, new_capital
from finanzr.domain.stocks import apply_splits, calculate_stock_positions
from finanzr.domain.traded_history import monthly_traded_values


class TestNetWorthDomain(unittest.TestCase):
    def test_current_total_accepts_plain_records(self):
        records = [
            {"fecha": "2026-01-31", "cuenta_id": "a", "saldo": "100.10"},
            {"fecha": "2026-02-28", "cuenta_id": "a", "saldo": "120.20"},
            {"fecha": "2026-01-31", "cuenta_id": "b", "saldo": "30.30"},
        ]

        self.assertEqual(current_total(records, "saldo"), 150.5)

    def test_monthly_history_uses_decimal_input_without_float_drift(self):
        result = monthly_history(
            savings=[
                {"fecha": "2026-01-31", "cuenta_id": 1, "saldo": "0.10", "aporte": "0.10"},
                {"fecha": "2026-02-28", "cuenta_id": 1, "saldo": "0.30", "aporte": "0.20"},
            ],
            investments=[
                {"fecha": "2026-01-31", "cuenta_id": 1, "valor": "0.20", "aporte": "0.20"},
            ],
            real_estate=[],
        )

        self.assertEqual(result[-1]["ahorro"], 0.3)
        self.assertEqual(result[-1]["ahorro_intereses"], 0.0)
        self.assertEqual(result[-1]["balances"], 0.2)
        self.assertEqual(result[-1]["balance_aportes"], 0.0)
        self.assertEqual(result[-1]["inversiones"], 0.2)
        self.assertEqual(result[-1]["total"], 0.5)

    def test_monthly_investment_pnl_uses_previous_value_and_contribution(self):
        history = [
            {"fecha": "2026-01-31", "cuenta_id": 1, "valor": "1000"},
            {"fecha": "2026-02-28", "cuenta_id": 2, "valor": "9999"},
        ]

        result = monthly_pnl(
            history,
            account_id=1,
            date="2026-02-28",
            value="1250",
            contribution="100",
            explicit_pnl=None,
        )

        self.assertEqual(result, 150.0)

    def test_monthly_investment_pnl_accepts_uuid_native_account_ids(self):
        account_id = UUID("11111111-1111-1111-1111-111111111111")
        history = [
            {
                "fecha": "2026-01-31",
                "cuenta_id": str(account_id),
                "valor": "1000",
            }
        ]

        result = monthly_pnl(
            history,
            account_id=account_id,
            date="2026-02-28",
            value="1250",
            contribution="100",
            explicit_pnl=None,
        )

        self.assertEqual(result, 150.0)


class TestRealEstateDomain(unittest.TestCase):
    def test_native_capital_fields_drive_current_and_new_capital(self):
        project = {"initial_capital": "750.25", "new_capital": "700.00"}

        self.assertEqual(live_capital(project), 750.25)
        self.assertEqual(new_capital(project), 700.0)

    def test_return_date_does_not_reduce_previous_months(self):
        project = {
            "start_date": "2026-01-10",
            "return_date": "2026-03-15",
            "initial_capital": "1000.00",
            "returned_capital": "400.00",
        }

        self.assertEqual(live_capital_for_month(project, "2026-02"), 1000.0)
        self.assertEqual(live_capital_for_month(project, "2026-03"), 600.0)

    def test_multiple_returns_reduce_capital_on_each_effective_month(self):
        project = {
            "start_date": "2025-09-01",
            "initial_capital": "1500.00",
            "returned_capital": "1500.00",
            "movements": [
                {
                    "flow_type": "capital_return",
                    "effective_date": "2026-06-22",
                    "amount": "970.96",
                },
                {
                    "flow_type": "profit",
                    "effective_date": "2026-06-22",
                    "amount": "72.18",
                },
                {
                    "flow_type": "capital_return",
                    "effective_date": "2026-07-14",
                    "amount": "529.04",
                },
            ],
        }

        self.assertEqual(live_capital_for_month(project, "2026-05"), 1500.0)
        self.assertEqual(live_capital_for_month(project, "2026-06"), 529.04)
        self.assertEqual(live_capital_for_month(project, "2026-07"), 0.0)


class TestPositionDomain(unittest.TestCase):
    def test_fund_realized_pnl_uses_aggregate_cost_policy_and_base_fallback(self):
        orders = [
            {
                "isin": "FUND",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "10",
                "importe_neto": "100",
                "importe_base": "100",
            },
            {
                "isin": "FUND",
                "tipo_operacion": "REEMBOLSO",
                "titulos": "4",
                "importe_neto": "60",
                "importe_base": "60",
            },
            {
                "isin": "FUND",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "2",
                "importe_neto": "30",
                "importe_base": None,
            },
            {
                "isin": "FUND",
                "tipo_operacion": "REEMBOLSO",
                "titulos": "3",
                "importe_neto": "51",
                "importe_base": "51",
            },
            {
                "isin": "FUND",
                "tipo_operacion": "SUSCR.POR TRASPASO I",
                "titulos": "5",
                "importe_neto": "50",
                "importe_base": "50",
            },
            {
                "isin": "FUND",
                "tipo_operacion": "REEMB.POR TRASPASO I",
                "titulos": "5",
                "importe_neto": "65",
                "importe_base": "65",
            },
        ]

        result = calculate_fund_realized_pnl(orders)

        self.assertAlmostEqual(result, Decimal("832") / Decimal("17"), places=24)
        self.assertEqual(calculate_fund_realized_pnl([]), Decimal("0"))

    def test_stock_position_combines_split_and_proportional_sale(self):
        orders = [
            {
                "fecha_operacion": "2025-06-01",
                "isin": "TEST",
                "nombre_activo": "Demo",
                "titulos": "10",
                "precio_compra": "100",
                "importe_neto": "1000",
                "tipo_operacion": "Compra",
            },
            {
                "fecha_operacion": "2025-06-20",
                "isin": "TEST",
                "nombre_activo": "Demo",
                "titulos": "5",
                "precio_compra": "70",
                "importe_neto": "350",
                "tipo_operacion": "Venta",
            },
        ]

        result = calculate_stock_positions(
            orders, {"TEST": "60"}, [{"isin": "TEST", "fecha": "2025-06-10", "ratio": "2"}]
        )[0]

        self.assertEqual(result["titulos"], 15.0)
        self.assertEqual(result["coste_total"], 750.0)
        self.assertEqual(result["pnl"], 150.0)
        self.assertEqual(result["pnl_realizada"], 100.0)

    def test_splits_return_new_records_and_ignore_invalid_ratios(self):
        original = [
            {
                "fecha_operacion": "2025-01-01",
                "isin": "TEST",
                "titulos": 1,
                "precio_compra": 90,
                "importe_neto": 90,
            }
        ]

        adjusted = apply_splits(
            original,
            [
                {"isin": "TEST", "fecha": "2025-02-01", "ratio": "invalid"},
                {"isin": "TEST", "fecha": "2025-02-01", "ratio": 3},
            ],
        )

        self.assertEqual(original[0]["titulos"], 1)
        self.assertEqual(adjusted[0]["titulos"], 3.0)
        self.assertEqual(adjusted[0]["precio_compra"], 30.0)

    def test_crypto_positions_are_sorted_by_asset_id(self):
        orders = [
            {
                "symbol": "ETH",
                "nombre_activo": "Ethereum",
                "fecha_operacion": "2026-01-01",
                "titulos": 1,
                "importe_neto": 100,
                "tipo_operacion": "Compra",
            },
            {
                "symbol": "BTC",
                "nombre_activo": "Bitcoin",
                "fecha_operacion": "2026-01-01",
                "titulos": 1,
                "importe_neto": 200,
                "tipo_operacion": "Compra",
            },
        ]

        result = calculate_crypto_positions(orders, {"BTC": 250, "ETH": 120})

        self.assertEqual([position["symbol"] for position in result], ["BTC", "ETH"])

    def test_fund_position_excludes_transfer_as_new_money(self):
        orders = [
            {
                "isin": "FUND",
                "cuenta_id": 1,
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "10",
                "importe_neto": "100",
            },
            {
                "isin": "FUND",
                "cuenta_id": 1,
                "tipo_operacion": "REEMBOLSO",
                "titulos": "4",
                "importe_neto": "44",
            },
            {
                "isin": "OTHER",
                "cuenta_id": 2,
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "10",
            },
        ]

        result = calculate_fund_positions(
            orders,
            {"FUND": {"nombre": "Fondo", "tipo": "RV", "subtipo": "Global"}},
            {"FUND": "12"},
            account_id=1,
        )

        self.assertEqual(
            result,
            [
                {
                    "isin": "FUND",
                    "nombre": "Fondo",
                    "tipo": "RV",
                    "subtipo": "Global",
                    "total_invertido": 60.0,
                    "participaciones": 6.0,
                    "precio_medio": 10.0,
                    "precio_actual": 12.0,
                    "valor_actual": 72.0,
                    "pnl": 12.0,
                    "pnl_pct": 0.2,
                    "moneda": "EUR",
                }
            ],
        )

    def test_monthly_zero_price_replaces_cost_and_carries_forward(self):
        order = {
            "fecha_operacion": "2026-01-15",
            "symbol": "SYN",
            "tipo_operacion": "Compra",
            "titulos": "2",
            "importe_neto": "15",
        }
        values = monthly_traded_values(
            kind="crypto",
            ordered_months=["2026-01", "2026-02", "2026-03"],
            transaction_rows=[order],
            prices_by_month={"2026-02": {"SYN": Decimal("0")}},
        )
        self.assertEqual(values, [15.0, 0.0, 0.0])

    def test_monthly_traded_values_preserves_sequential_float_accumulation(self):
        assets = [("A", Decimal("0.1")), ("B", Decimal("0.2")), ("C", Decimal("0.3"))]
        prices_by_month = {"2026-01": dict(assets)}
        cases = [
            ("fund", "isin", "SUSCRIPCION"),
            ("stock", "isin", "Compra"),
            ("crypto", "symbol", "Compra"),
        ]

        for kind, asset_key, operation in cases:
            rows = [
                {
                    "fecha_operacion": "2026-01-15",
                    asset_key: asset_id,
                    "tipo_operacion": operation,
                    "titulos": "1",
                    "importe_neto": str(price),
                }
                for asset_id, price in assets
            ]
            with self.subTest(kind=kind):
                result = monthly_traded_values(
                    kind=kind,
                    ordered_months=["2026-01"],
                    transaction_rows=rows,
                    prices_by_month=prices_by_month,
                )
                self.assertEqual(result, [0.6000000000000001])


class TestMonthlyFundHistory(unittest.TestCase):
    @staticmethod
    def _reference_monthly_fund_values(ordered_months, transaction_rows, prices_by_month):
        dated_rows = [
            (str((row.get("fecha_liquidacion") or row.get("fecha_operacion")) or "")[:7], row)
            for row in transaction_rows
        ]
        prices_as_of = {}
        values = []
        for month in ordered_months:
            for key, close_value in (prices_by_month.get(month) or {}).items():
                prices_as_of[key] = close_value
            rows_as_of = [row for eff_month, row in dated_rows if eff_month <= month]
            if not rows_as_of:
                values.append(0.0)
                continue
            positions = calculate_fund_positions(rows_as_of, {}, prices_as_of)
            total = 0.0
            for position in positions:
                marked = position.get("valor_actual")
                if marked is not None and marked != "":
                    total += float(marked)
                else:
                    total += float(position.get("total_invertido") or 0.0)
            values.append(total)
        return values

    def test_out_of_order_settlement_replays_in_original_order(self):
        # In 28-digit Decimal precision:
        # Original order: 1e27 + 0.4 + 0.4 - 1e27 == 0 (0.4 is absorbed into 1e27).
        # Settlement order without replay: (0.4 + 0.4) + 1e27 - 1e27 == 1.
        rows = [
            {
                "isin": "SYN_REPLAY",
                "fecha_operacion": "2026-01-10",
                "fecha_liquidacion": "2026-02-02",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "1000000000000000000000000000",
            },
            {
                "isin": "SYN_REPLAY",
                "fecha_operacion": "2026-01-11",
                "fecha_liquidacion": "2026-01-15",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "0.4",
            },
            {
                "isin": "SYN_REPLAY",
                "fecha_operacion": "2026-01-12",
                "fecha_liquidacion": "2026-01-16",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "0.4",
            },
            {
                "isin": "SYN_REPLAY",
                "fecha_operacion": "2026-02-01",
                "fecha_liquidacion": "2026-02-03",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "-1000000000000000000000000000",
            },
        ]
        apply_calls = 0
        original_apply = FundPositionAccumulator.apply

        def counting_apply(acc, order):
            nonlocal apply_calls
            apply_calls += 1
            return original_apply(acc, order)

        with patch.object(FundPositionAccumulator, "apply", counting_apply):
            result = monthly_traded_values(
                kind="fund",
                ordered_months=["2026-01", "2026-02"],
                transaction_rows=rows,
                prices_by_month={},
            )

        self.assertEqual(result, [0.8, 0.0])
        # 2 rows applied in 2026-01 + 4 rows replayed in 2026-02.
        self.assertEqual(apply_calls, 6)

    def test_newest_first_input_applies_each_row_once(self):
        ordered_months = [f"2025-{month:02d}" for month in range(1, 13)]
        rows = []
        # Newest-first ordering (matching Django Transaction.Meta.ordering).
        for month in range(12, 0, -1):
            rows.append(
                {
                    "isin": "SYN_NF_A",
                    "fecha_operacion": f"2025-{month:02d}-15",
                    "fecha_liquidacion": f"2025-{month:02d}-17",
                    "tipo_operacion": "REEMBOLSO" if month % 4 == 0 else "SUSCRIPCION",
                    "titulos": "2.5" if month % 4 == 0 else "5.125",
                    "importe_neto": "25.00" if month % 4 == 0 else f"{50 + month}.33",
                }
            )
            rows.append(
                {
                    "isin": "SYN_NF_B",
                    "fecha_operacion": f"2025-{month:02d}-10",
                    "fecha_liquidacion": f"2025-{month:02d}-12",
                    "tipo_operacion": "SUSCR.POR TRASPASO I",
                    "titulos": "3.0005",
                    "importe_neto": f"{30 + month}.17",
                }
            )
        prices_by_month = {
            "2025-06": {"SYN_NF_A": Decimal("11.25")},
            "2025-12": {"SYN_NF_A": Decimal("12.50"), "SYN_NF_B": Decimal("14.10")},
        }
        apply_calls = 0
        original_apply = FundPositionAccumulator.apply

        def counting_apply(acc, order):
            nonlocal apply_calls
            apply_calls += 1
            return original_apply(acc, order)

        with patch.object(FundPositionAccumulator, "apply", counting_apply):
            actual = monthly_traded_values(
                kind="fund",
                ordered_months=ordered_months,
                transaction_rows=rows,
                prices_by_month=prices_by_month,
            )

        expected = self._reference_monthly_fund_values(ordered_months, rows, prices_by_month)
        self.assertEqual(actual, expected)
        self.assertEqual(apply_calls, len(rows))

    def test_forced_bound_failure_replays_and_matches_reference(self):
        # 1e20 + 1e-15 requires 36 significant digits (> prec - 1 = 27), forcing replay.
        rows = [
            {
                "isin": "SYN_BOUND",
                "fecha_operacion": "2026-03-01",
                "fecha_liquidacion": "2026-03-02",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "5.0",
            },
            {
                "isin": "SYN_BOUND",
                "fecha_operacion": "2026-02-01",
                "fecha_liquidacion": "2026-02-02",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1e-15",
                "importe_neto": "1e-15",
            },
            {
                "isin": "SYN_BOUND",
                "fecha_operacion": "2026-01-01",
                "fecha_liquidacion": "2026-01-02",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1e20",
                "importe_neto": "1e20",
            },
        ]
        ordered_months = ["2026-01", "2026-02", "2026-03"]
        apply_calls = 0
        original_apply = FundPositionAccumulator.apply

        def counting_apply(acc, order):
            nonlocal apply_calls
            apply_calls += 1
            return original_apply(acc, order)

        with patch.object(FundPositionAccumulator, "apply", counting_apply):
            actual = monthly_traded_values(
                kind="fund",
                ordered_months=ordered_months,
                transaction_rows=rows,
                prices_by_month={},
            )

        expected = self._reference_monthly_fund_values(ordered_months, rows, {})
        self.assertEqual(actual, expected)
        # Month 1: 1 apply; Month 2: bound fails -> 2 replayed; Month 3: stays replay -> 3 replayed.
        self.assertEqual(apply_calls, 6)

    def test_transfers_subscribe_and_redeem(self):
        rows = [
            {
                "isin": "SYN_TR",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCR.POR TRASPASO I",
                "titulos": "10",
                "importe_neto": "100",
            },
            {
                "isin": "SYN_TR",
                "fecha_operacion": "2026-02-10",
                "tipo_operacion": "REEMB.POR TRASPASO I",
                "titulos": "4",
                "importe_neto": "48",
            },
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-02", "2026-03"],
            transaction_rows=rows,
            prices_by_month={"2026-03": {"SYN_TR": Decimal("12.5")}},
        )
        self.assertEqual(result, [100.0, 60.0, 75.0])

    def test_full_close_then_reopen(self):
        rows = [
            {
                "isin": "SYN_REOPEN",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "10",
                "importe_neto": "100",
            },
            {
                "isin": "SYN_REOPEN",
                "fecha_operacion": "2026-02-05",
                "tipo_operacion": "REEMBOLSO",
                "titulos": "10",
                "importe_neto": "120",
            },
            {
                "isin": "SYN_REOPEN",
                "fecha_operacion": "2026-03-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "5",
                "importe_neto": "60",
            },
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-02", "2026-03", "2026-04"],
            transaction_rows=rows,
            prices_by_month={"2026-04": {"SYN_REOPEN": Decimal("11")}},
        )
        # Month 3 uses aggregate cost: total_invested=160, bought=15, sold=10 -> 53.33.
        self.assertEqual(result, [100.0, 0.0, 53.33, 55.0])

    def test_residual_quantity_threshold_around_0_0001(self):
        rows = [
            {
                "isin": "SYN_BELOW",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1.0001",
                "importe_neto": "100.01",
            },
            {
                "isin": "SYN_BELOW",
                "fecha_operacion": "2026-02-05",
                "tipo_operacion": "REEMBOLSO",
                "titulos": "1.0000",
                "importe_neto": "100.00",
            },
            {
                "isin": "SYN_ABOVE",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1.00011",
                "importe_neto": "100.011",
            },
            {
                "isin": "SYN_ABOVE",
                "fecha_operacion": "2026-02-05",
                "tipo_operacion": "REEMBOLSO",
                "titulos": "1.0000",
                "importe_neto": "100.00",
            },
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-02"],
            transaction_rows=rows,
            prices_by_month={
                "2026-02": {
                    "SYN_BELOW": Decimal("1000"),
                    "SYN_ABOVE": Decimal("1000"),
                }
            },
        )
        # In 2026-02: SYN_BELOW has net 0.0001 (skipped), SYN_ABOVE has net 0.00011 -> 0.11.
        self.assertEqual(result, [200.02, 0.11])

    def test_missing_price_vs_zero_price(self):
        rows = [
            {
                "isin": "SYN_ZERO",
                "fecha_operacion": "2026-01-10",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "5",
                "importe_neto": "50",
            }
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-02", "2026-03", "2026-04"],
            transaction_rows=rows,
            prices_by_month={
                "2026-02": {"SYN_ZERO": Decimal("0")},
                "2026-04": {"SYN_ZERO": Decimal("12")},
            },
        )
        # Missing price -> cost (50.0); zero price -> 0.0 carried forward to 2026-03; then 60.0.
        self.assertEqual(result, [50.0, 0.0, 0.0, 60.0])

    def test_isin_order_follows_smallest_active_original_index(self):
        # In 2026-01 active rows are [B(0.2), C(0.3), A(0.05)].
        # In 2026-02 row 0 (A, +0.05 -> total 0.1) settles, moving A ahead of B and C:
        # [A(0.1), B(0.2), C(0.3)] -> (0.1 + 0.2) + 0.3 == 0.6000000000000001,
        # whereas settlement order [B(0.2), C(0.3), A(0.1)] would yield 0.6.
        rows = [
            {
                "isin": "SYN_A",
                "fecha_operacion": "2026-01-01",
                "fecha_liquidacion": "2026-02-01",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "0.5",
                "importe_neto": "0.05",
            },
            {
                "isin": "SYN_B",
                "fecha_operacion": "2026-01-02",
                "fecha_liquidacion": "2026-01-02",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "0.2",
            },
            {
                "isin": "SYN_C",
                "fecha_operacion": "2026-01-03",
                "fecha_liquidacion": "2026-01-03",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "0.3",
            },
            {
                "isin": "SYN_A",
                "fecha_operacion": "2026-01-04",
                "fecha_liquidacion": "2026-01-04",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "0.5",
                "importe_neto": "0.05",
            },
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-02"],
            transaction_rows=rows,
            prices_by_month={},
        )
        self.assertEqual(result, [0.55, 0.6000000000000001])

    def test_empty_dates_activate_from_first_month(self):
        rows = [
            {
                "isin": "SYN_EMPTY",
                "fecha_operacion": "",
                "fecha_liquidacion": None,
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "2",
                "importe_neto": "25.50",
            },
            {
                "isin": "SYN_AFTER",
                "fecha_operacion": "2027-01-01",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "10",
                "importe_neto": "500",
            },
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-02"],
            transaction_rows=rows,
            prices_by_month={"2026-02": {"SYN_EMPTY": Decimal("15")}},
        )
        self.assertEqual(result, [25.5, 30.0])

    def test_seeded_random_parity_with_reference_implementation(self):
        rng = random.Random(20260417)
        ordered_months = [
            f"{year}-{month:02d}" for year in range(2022, 2026) for month in range(1, 13)
        ]
        isins = [f"SYN{idx:03d}" for idx in range(8)]
        operations = [
            "SUSCRIPCION",
            "SUSCR.POR TRASPASO I",
            "REEMBOLSO",
            "REEMB.POR TRASPASO I",
            "DIVIDENDO",
            "COMISION",
        ]

        rows = []
        for _ in range(320):
            isin = rng.choice(isins)
            op = rng.choice(operations)
            op_idx = rng.randrange(len(ordered_months))
            lag = rng.choice([-2, -1, 0, 0, 0, 1, 2, 3])
            settle_idx = op_idx + lag
            if rng.random() < 0.03:
                fecha_op = ""
                fecha_liq = None
            else:
                fecha_op = f"{ordered_months[op_idx]}-{rng.randint(1, 28):02d}"
                if settle_idx < 0:
                    fecha_liq = "2021-12-15"
                elif settle_idx >= len(ordered_months):
                    fecha_liq = "2026-06-15"
                else:
                    fecha_liq = f"{ordered_months[settle_idx]}-{rng.randint(1, 28):02d}"

            qty = round(rng.uniform(0.00005, 15.0), 7)
            amt = rng.uniform(0.01, 500.0)
            row = {
                "isin": isin,
                "fecha_operacion": fecha_op,
                "fecha_liquidacion": fecha_liq,
                "tipo_operacion": op,
                "titulos": qty,
                "importe_neto": amt,
            }
            if rng.random() < 0.5:
                row["importe_base"] = rng.uniform(0.01, 500.0)
            rows.append(row)

        prices_by_month = {}
        for month in ordered_months:
            month_prices = {}
            for isin in isins:
                roll = rng.random()
                if roll < 0.05:
                    month_prices[isin] = Decimal("0")
                elif roll < 0.45:
                    month_prices[isin] = Decimal(f"{rng.uniform(1.0, 250.0):.6f}")
            if month_prices:
                prices_by_month[month] = month_prices

        newest_first_rows = sorted(
            rows, key=lambda item: str(item.get("fecha_operacion") or ""), reverse=True
        )
        for label, ordered_rows in (("shuffled", rows), ("newest_first", newest_first_rows)):
            expected = self._reference_monthly_fund_values(
                ordered_months, ordered_rows, prices_by_month
            )
            actual = monthly_traded_values(
                kind="fund",
                ordered_months=ordered_months,
                transaction_rows=ordered_rows,
                prices_by_month=prices_by_month,
            )

            self.assertEqual(len(actual), len(expected))
            for month, act, exp in zip(ordered_months, actual, expected, strict=True):
                self.assertEqual(act, exp, f"Mismatch ({label}) in {month}: {act!r} != {exp!r}")

    def test_closed_position_ignores_malformed_buy_cost(self):
        rows = [
            {
                "isin": "SYN_CLOSED",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "0.0001",
                "importe_neto": "not-a-number",
            }
        ]
        for trap_invalid in (True, False):
            with localcontext() as ctx:
                ctx.traps[InvalidOperation] = trap_invalid
                ctx.clear_flags()
                self.assertEqual(calculate_fund_positions(rows, {}, {}), [])
                self.assertFalse(ctx.flags[InvalidOperation])

            with localcontext() as ctx:
                ctx.traps[InvalidOperation] = trap_invalid
                ctx.clear_flags()
                self.assertEqual(
                    monthly_traded_values(
                        kind="fund",
                        ordered_months=["2026-01"],
                        transaction_rows=rows,
                        prices_by_month={},
                    ),
                    [0.0],
                )
                self.assertFalse(ctx.flags[InvalidOperation])

    def test_decimal_exception_precedence_matches_legacy_buy_sell_and_isin_order(self):
        rows = [
            {
                "isin": "SYN_PREC",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "REEMBOLSO",
                "titulos": "not-a-number",
                "importe_neto": "10",
            },
            {
                "isin": "SYN_PREC",
                "fecha_operacion": "2026-01-06",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1e30",
                "importe_neto": "10",
            },
            {
                "isin": "SYN_PREC",
                "fecha_operacion": "2026-01-07",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "10",
            },
        ]
        with localcontext() as ctx:
            ctx.traps[Inexact] = True
            with self.assertRaises(Inexact):
                calculate_fund_positions(rows, {}, {})
            with self.assertRaises(Inexact):
                monthly_traded_values(
                    kind="fund",
                    ordered_months=["2026-01"],
                    transaction_rows=rows,
                    prices_by_month={},
                )

    def test_marked_price_preserves_decimal_exceptions_and_nonfinite_cost(self):
        inexact_rows = [
            {
                "isin": "SYN_INEXACT",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "3",
                "importe_neto": "1",
            }
        ]
        with localcontext() as ctx:
            ctx.traps[Inexact] = True
            with self.assertRaises(Inexact):
                monthly_traded_values(
                    kind="fund",
                    ordered_months=["2026-01"],
                    transaction_rows=inexact_rows,
                    prices_by_month={"2026-01": {"SYN_INEXACT": Decimal("2")}},
                )

        nan_rows = [
            {
                "isin": "SYN_NAN",
                "fecha_operacion": "2026-01-05",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "3",
                "importe_neto": "NaN",
            }
        ]
        with self.assertRaises(InvalidOperation):
            monthly_traded_values(
                kind="fund",
                ordered_months=["2026-01"],
                transaction_rows=nan_rows,
                prices_by_month={"2026-01": {"SYN_NAN": Decimal("2")}},
            )

    def test_repeated_month_does_not_reapply_transaction_bucket(self):
        rows = [
            {
                "isin": "SYN_DUP",
                "fecha_operacion": "2026-01-10",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "1",
                "importe_neto": "1",
            }
        ]
        result = monthly_traded_values(
            kind="fund",
            ordered_months=["2026-01", "2026-01"],
            transaction_rows=rows,
            prices_by_month={},
        )
        self.assertEqual(result, [1.0, 1.0])


def _legacy_investment_performance(
    records,
    histories,
    *,
    kind="fund",
    account_id="all",
    splits=(),
    ignore_savebacks=False,
    timeline_start=None,
    timeline_end=None,
):
    """Exact pre-Phase-3 reference algorithm for parity verification."""
    from finanzr.domain.investment_performance import (
        _FUND_BUYS,
        _FUND_SELLS,
        _FUND_TRANSFER_IN,
        _FUND_TRANSFER_OUT,
        _TRADED_BUYS,
        _TRADED_SELLS,
        _account,
        _amount,
        _asset,
        _is_saveback,
        _operation,
        _quantity,
        _record_date,
        _record_sort_key,
        _text,
    )
    from finanzr.domain.money import ZERO, decimal

    selected_account = _text(account_id)
    selected = [
        dict(record)
        for record in records
        if (selected_account in {"", "all"} or _account(record) == selected_account)
        and (not timeline_end or _record_date(record) <= timeline_end)
    ]
    buys = _FUND_BUYS if kind == "fund" else _TRADED_BUYS
    sells = _FUND_SELLS if kind == "fund" else _TRADED_SELLS
    external_buys = {"SUSCRIPCION", "buy", "BUY"} if kind == "fund" else _TRADED_BUYS
    external_sells = {"REEMBOLSO", "sell", "SELL"} if kind == "fund" else _TRADED_SELLS
    selected.sort(key=_record_sort_key)
    usable_assets = {
        _asset(record, kind)
        for record in selected
        if _asset(record, kind)
        and _asset(record, kind) in histories
        and histories[_asset(record, kind)]
    }
    if not usable_assets:
        return []
    all_dates_set = {
        _text(value)[:10]
        for asset in usable_assets
        for value in histories.get(asset, {})
        if _text(value)[:10]
        and (not timeline_start or _text(value)[:10] >= timeline_start)
        and (not timeline_end or _text(value)[:10] <= timeline_end)
    }
    all_dates_set.update(
        _record_date(record)
        for record in selected
        if _record_date(record)
        and (not timeline_start or _record_date(record) >= timeline_start)
        and (not timeline_end or _record_date(record) <= timeline_end)
    )
    all_dates = sorted(all_dates_set)
    if not all_dates:
        return []
    grouped_splits = {}
    if kind == "stock":
        for split in splits:
            asset = _text(split.get("isin") or split.get("asset_id"))
            if asset:
                grouped_splits.setdefault(asset, []).append(split)

    def split_factor(asset, order_date, as_of):
        factor = Decimal("1")
        for split in grouped_splits.get(asset, ()):
            split_date = _text(split.get("fecha") or split.get("effective_date"))[:10]
            if not split_date or not (order_date < split_date <= as_of):
                continue
            try:
                ratio = decimal(split.get("ratio"))
            except (ArithmeticError, ValueError):
                continue
            if ratio > ZERO:
                factor *= ratio
        return factor

    def amount_for(record):
        if ignore_savebacks and kind == "stock" and _is_saveback(record):
            return ZERO
        return _amount(record)

    data = []
    for as_of in all_dates:
        if kind == "fund" and selected_account in {"", "all"}:
            out = sum(
                (
                    _amount(r)
                    for r in selected
                    if _operation(r) == _FUND_TRANSFER_OUT and _record_date(r) <= as_of
                ),
                ZERO,
            )
            inc = sum(
                (
                    _amount(r)
                    for r in selected
                    if _operation(r) == _FUND_TRANSFER_IN and _record_date(r) <= as_of
                ),
                ZERO,
            )
            total_value = max(ZERO, out - inc)
        else:
            total_value = ZERO
        priced_asset = False
        for asset in sorted(usable_assets):
            available_prices = {
                _text(value)[:10]: price
                for value, price in histories.get(asset, {}).items()
                if _text(value)[:10] <= as_of and price not in (None, "")
            }
            raw_price = available_prices.get(max(available_prices)) if available_prices else None
            if raw_price in (None, ""):
                continue
            priced_asset = True
            quantity = ZERO
            for record in selected:
                if _asset(record, kind) != asset or _record_date(record) > as_of:
                    continue
                operation = _operation(record)
                sign = (
                    Decimal("1")
                    if operation in buys
                    else Decimal("-1")
                    if operation in sells
                    else ZERO
                )
                if sign:
                    quantity += (
                        sign * _quantity(record) * split_factor(asset, _record_date(record), as_of)
                    )
            if quantity > ZERO:
                total_value += quantity * decimal(raw_price)
        contributions = sum(
            (
                amount_for(r)
                for r in selected
                if _operation(r) in external_buys and _record_date(r) <= as_of
            ),
            ZERO,
        )
        withdrawals = sum(
            (
                amount_for(r)
                for r in selected
                if _operation(r) in external_sells and _record_date(r) <= as_of
            ),
            ZERO,
        )
        if kind == "fund" and selected_account not in {"", "all"}:
            contributions += sum(
                (
                    _amount(r)
                    for r in selected
                    if _operation(r) == _FUND_TRANSFER_IN and _record_date(r) <= as_of
                ),
                ZERO,
            )
            withdrawals += sum(
                (
                    _amount(r)
                    for r in selected
                    if _operation(r) == _FUND_TRANSFER_OUT and _record_date(r) <= as_of
                ),
                ZERO,
            )
        invested = max(ZERO, contributions - withdrawals)
        pnl = total_value + withdrawals - contributions
        if not priced_asset or (
            total_value <= ZERO and contributions <= ZERO and withdrawals <= ZERO
        ):
            continue
        pnl_pct = (pnl / contributions * Decimal("100")) if contributions > ZERO else ZERO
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


class TestInvestmentPerformanceDomain(unittest.TestCase):
    def test_seeded_random_parity_with_reference_across_kinds_splits_transfers_and_windows(self):
        rng = random.Random(20261225)
        calendar = [f"2026-{m:02d}-{d:02d}" for m in range(1, 7) for d in (1, 5, 10, 15, 20, 25)]

        for scenario in range(300):
            kind = ("fund", "stock", "crypto")[scenario % 3]
            asset_key = "symbol" if kind == "crypto" else "isin"
            assets = [f"SYN{i}" for i in range(1, rng.randint(2, 6))]
            accounts = ["acc-1", "acc-2"]
            account_id = rng.choice(["all", "acc-1", "acc-2"])
            ignore_savebacks = rng.choice([False, True])

            records = []
            for idx in range(rng.randint(1, 25)):
                asset = rng.choice(assets)
                tx_date = rng.choice(calendar) if rng.random() > 0.05 else ""
                if kind == "fund":
                    op = rng.choice(
                        [
                            "SUSCRIPCION",
                            "REEMBOLSO",
                            "SUSCR.POR TRASPASO I",
                            "REEMB.POR TRASPASO I",
                            "UNKNOWN",
                        ]
                    )
                else:
                    op = rng.choice(["Compra", "Venta", "buy", "sell", "DIVIDEND"])
                records.append(
                    {
                        "id": f"00000000-0000-0000-0000-{idx:012d}",
                        "cuenta_id": rng.choice(accounts),
                        asset_key: asset,
                        "fecha_operacion": tx_date,
                        "tipo_operacion": op,
                        "titulos": Decimal(str(rng.randint(1, 20))) / Decimal("4"),
                        "importe_neto": Decimal(str(rng.randint(50, 1000))) / Decimal("2"),
                        "es_saveback": kind == "stock" and rng.random() < 0.2,
                        "plataforma": rng.choice(["Trade Republic", "Synthetic Broker"]),
                    }
                )
            rng.shuffle(records)

            histories = {}
            for asset in assets:
                if rng.random() < 0.15:
                    histories[asset] = {}
                    continue
                series = {}
                for day in calendar:
                    if rng.random() < 0.6:
                        if rng.random() < 0.08:
                            series[day] = None
                        else:
                            # Include colliding 10-char keys (date + timestamp, or valid + None)
                            series[day] = round(rng.uniform(5.0, 250.0), 4)
                            if rng.random() < 0.12:
                                series[f"{day}T12:00:00Z"] = round(rng.uniform(5.0, 250.0), 4)
                            elif rng.random() < 0.08:
                                series[f"{day}T15:00:00Z"] = None
                histories[asset] = series

            splits = []
            if kind == "stock":
                for _ in range(rng.randint(0, 5)):
                    splits.append(
                        {
                            "isin": rng.choice(assets),
                            "fecha": rng.choice(calendar),
                            "ratio": rng.choice(["2", "3", "0.5", "0", "-1", "bad"]),
                        }
                    )

            t_start = rng.choice([None, calendar[0], calendar[8], calendar[18]])
            t_end = rng.choice([None, calendar[15], calendar[-1]])
            if t_start and t_end and t_start > t_end:
                t_start, t_end = t_end, t_start

            expected = _legacy_investment_performance(
                records,
                histories,
                kind=kind,
                account_id=account_id,
                splits=splits,
                ignore_savebacks=ignore_savebacks,
                timeline_start=t_start,
                timeline_end=t_end,
            )
            actual = calculate_investment_performance(
                records,
                histories,
                kind=kind,
                account_id=account_id,
                splits=splits,
                ignore_savebacks=ignore_savebacks,
                timeline_start=t_start,
                timeline_end=t_end,
            )
            self.assertEqual(actual, expected, f"Parity mismatch on scenario {scenario} ({kind})")

    def test_active_performance_assets_prunes_pre_window_closed_positions_with_splits(self):
        records = [
            # SOLD_PRE: bought 10, split 2:1 -> 20, sold 20 before timeline_start -> inactive
            {
                "id": "1",
                "cuenta_id": "acc-1",
                "isin": "SOLD_PRE",
                "fecha_operacion": "2024-01-10",
                "tipo_operacion": "Compra",
                "titulos": "10",
                "importe_neto": "100",
            },
            {
                "id": "2",
                "cuenta_id": "acc-1",
                "isin": "SOLD_PRE",
                "fecha_operacion": "2024-07-10",
                "tipo_operacion": "Venta",
                "titulos": "20",
                "importe_neto": "250",
            },
            # OPEN_PRE: bought 10, split 2:1 -> 20, sold 15 -> 5 remaining -> active!
            {
                "id": "3",
                "cuenta_id": "acc-1",
                "isin": "OPEN_PRE",
                "fecha_operacion": "2024-01-10",
                "tipo_operacion": "Compra",
                "titulos": "10",
                "importe_neto": "100",
            },
            {
                "id": "4",
                "cuenta_id": "acc-1",
                "isin": "OPEN_PRE",
                "fecha_operacion": "2024-07-10",
                "tipo_operacion": "Venta",
                "titulos": "15",
                "importe_neto": "180",
            },
            # TRADED_IN_WINDOW: traded inside window -> active!
            {
                "id": "5",
                "cuenta_id": "acc-1",
                "isin": "TRADED_IN",
                "fecha_operacion": "2026-03-01",
                "tipo_operacion": "Compra",
                "titulos": "1",
                "importe_neto": "50",
            },
            # OTHER_ACC: only in acc-2
            {
                "id": "6",
                "cuenta_id": "acc-2",
                "isin": "OTHER_ACC",
                "fecha_operacion": "2026-03-01",
                "tipo_operacion": "Compra",
                "titulos": "1",
                "importe_neto": "50",
            },
        ]
        splits = [
            {"isin": "SOLD_PRE", "fecha": "2024-06-01", "ratio": "2"},
            {"isin": "OPEN_PRE", "fecha": "2024-06-01", "ratio": "2"},
        ]

        all_active = active_performance_assets(
            records,
            kind="stock",
            account_id="all",
            splits=splits,
            timeline_start="2026-01-01",
            timeline_end="2026-12-31",
        )
        self.assertEqual(all_active, {"OPEN_PRE", "TRADED_IN", "OTHER_ACC"})

        acc1_active = active_performance_assets(
            records,
            kind="stock",
            account_id="acc-1",
            splits=splits,
            timeline_start="2026-01-01",
            timeline_end="2026-12-31",
        )
        self.assertEqual(acc1_active, {"OPEN_PRE", "TRADED_IN"})

        # Without timeline_start, all assets present in selected records are active
        self.assertEqual(
            active_performance_assets(
                records, kind="stock", account_id="acc-1", splits=splits, timeline_end="2026-12-31"
            ),
            {"SOLD_PRE", "OPEN_PRE", "TRADED_IN"},
        )

    def test_active_performance_assets_edge_cases_and_non_finite_splits(self):
        # Empty trade_date + split on timeline_start + post-timeline_end trade + fund transfers
        stock_records = [
            {
                "id": "1",
                "cuenta_id": "a1",
                "isin": "EMPTY_DATE_OPEN",
                "fecha_operacion": "",
                "tipo_operacion": "Compra",
                "titulos": "5",
                "importe_neto": "50",
            },
            {
                "id": "2",
                "cuenta_id": "a1",
                "isin": "AFTER_END",
                "fecha_operacion": "2027-02-01",
                "tipo_operacion": "Compra",
                "titulos": "5",
                "importe_neto": "50",
            },
            {
                "id": "3",
                "cuenta_id": "a1",
                "isin": "SPLIT_ON_START",
                "fecha_operacion": "2025-01-01",
                "tipo_operacion": "Compra",
                "titulos": "2",
                "importe_neto": "20",
            },
        ]
        splits = [
            {"isin": "EMPTY_DATE_OPEN", "fecha": "2026-01-01", "ratio": "2"},
            {"isin": "SPLIT_ON_START", "fecha": "2026-01-01", "ratio": "2"},
            {"isin": "SPLIT_ON_START", "fecha": "2026-01-01", "ratio": "NaN"},
            {"isin": "SPLIT_ON_START", "fecha": "2026-01-01", "ratio": "Infinity"},
            {"isin": "SPLIT_ON_START", "fecha": "2026-02-01", "ratio": "3"},
        ]
        active_stocks = active_performance_assets(
            stock_records,
            kind="stock",
            splits=splits,
            timeline_start="2026-01-01",
            timeline_end="2026-12-31",
        )
        self.assertEqual(active_stocks, {"EMPTY_DATE_OPEN", "SPLIT_ON_START"})

        # Fund transfers: pre-window transfer-out closes A; transfer-in opens B
        fund_records = [
            {
                "id": "1",
                "cuenta_id": "f1",
                "isin": "FUND_A",
                "fecha_operacion": "2025-01-01",
                "tipo_operacion": "SUSCRIPCION",
                "titulos": "10",
                "importe_neto": "100",
            },
            {
                "id": "2",
                "cuenta_id": "f1",
                "isin": "FUND_A",
                "fecha_operacion": "2025-06-01",
                "tipo_operacion": "REEMB.POR TRASPASO I",
                "titulos": "10",
                "importe_neto": "120",
            },
            {
                "id": "3",
                "cuenta_id": "f1",
                "isin": "FUND_B",
                "fecha_operacion": "2025-06-02",
                "tipo_operacion": "SUSCR.POR TRASPASO I",
                "titulos": "12",
                "importe_neto": "120",
            },
        ]
        self.assertEqual(
            active_performance_assets(
                fund_records,
                kind="fund",
                timeline_start="2026-01-01",
                timeline_end="2026-12-31",
            ),
            {"FUND_B"},
        )

    def test_multiple_same_day_splits_same_day_trade_and_terminal_sale_after_last_quote(self):
        records = [
            {
                "id": "1",
                "cuenta_id": "a1",
                "isin": "STK",
                "fecha_operacion": "2026-01-01",
                "tipo_operacion": "Compra",
                "titulos": "10",
                "importe_neto": "100",
            },
            # Same-day trade on split date must NOT be multiplied by the same-day splits
            {
                "id": "2",
                "cuenta_id": "a1",
                "isin": "STK",
                "fecha_operacion": "2026-01-10",
                "tipo_operacion": "Compra",
                "titulos": "5",
                "importe_neto": "25",
            },
            # Terminal full sale after the last market quote (10 * 2 * 3 + 5 = 65 shares)
            {
                "id": "3",
                "cuenta_id": "a1",
                "isin": "STK",
                "fecha_operacion": "2026-01-20",
                "tipo_operacion": "Venta",
                "titulos": "65",
                "importe_neto": "325",
            },
        ]
        splits = [
            {"isin": "STK", "fecha": "2026-01-10", "ratio": "2"},
            {"isin": "STK", "fecha": "2026-01-10", "ratio": "3"},
            {"isin": "STK", "fecha": "2026-01-10", "ratio": "NaN"},
            {"isin": "STK", "fecha": "2026-01-10", "ratio": "Infinity"},
        ]
        histories = {"STK": {"2026-01-01": 10, "2026-01-10": 5, "2026-01-15": 6}}

        result = calculate_investment_performance(
            records,
            histories,
            kind="stock",
            splits=splits,
            timeline_start="2026-01-01",
            timeline_end="2026-01-31",
        )
        # 2026-01-10: 65 shares * 5 = 325; 2026-01-15: 65 * 6 = 390; 2026-01-20: 0 shares, +200 PnL
        self.assertEqual(
            [(p["fecha"], p["valor"], p["pnl"]) for p in result],
            [
                ("2026-01-01", 100.0, 0.0),
                ("2026-01-10", 325.0, 200.0),
                ("2026-01-15", 390.0, 265.0),
                ("2026-01-20", 0.0, 200.0),
            ],
        )


if __name__ == "__main__":
    unittest.main()
