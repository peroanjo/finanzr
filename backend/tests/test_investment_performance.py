"""Domain and API coverage for investment performance."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from apps.accounts.models import Account
from apps.api import performance_views, section_traded_queries
from apps.market_data.fx import FxConversion
from apps.market_data.history import invalidate_instrument_chart_cache
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceInstrument,
)
from apps.market_data.yahoo import MarketDataError
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceMembership, WorkspaceSection
from django.utils import timezone
from rest_framework.test import APIClient

from finanzr.domain.investment_performance import (
    PerformanceValuation,
    _record_sort_key,
    calculate_investment_performance,
)
from tests.section_helpers import section_for, section_url


def _seed_section_position(
    workspace: Workspace,
    template_key: str,
    *,
    kind: str,
    identity: str,
    trade_date: str = "2026-01-01",
    quantity: Decimal = Decimal("1"),
    net_amount: Decimal = Decimal("100"),
    operation_type: str = Transaction.OperationType.BUY,
) -> tuple[WorkspaceSection, Account, Instrument]:
    section = section_for(workspace, template_key)
    account_kind = {
        Instrument.Kind.FUND: Account.Kind.FUNDS,
        Instrument.Kind.STOCK: Account.Kind.STOCKS,
        Instrument.Kind.CRYPTO: Account.Kind.CRYPTO,
    }[Instrument.Kind(kind)]
    account, _ = Account.objects.get_or_create(
        workspace=workspace,
        section=section,
        name=f"Synthetic {kind} account",
        defaults={
            "kind": account_kind,
            "tracking_mode": Account.TrackingMode.TRADED,
            "currency": workspace.base_currency,
        },
    )
    scheme = (
        InstrumentIdentifier.Scheme.CRYPTO_SYMBOL
        if kind == Instrument.Kind.CRYPTO
        else InstrumentIdentifier.Scheme.ISIN
    )
    instrument = Instrument.objects.create(
        kind=kind, name=f"Synthetic {identity}", quote_currency="EUR"
    )
    InstrumentIdentifier.objects.create(
        instrument=instrument, scheme=scheme, value=identity, is_primary=True
    )
    WorkspaceInstrument.objects.create(workspace=workspace, instrument=instrument)
    Transaction.objects.create(
        account=account,
        instrument=instrument,
        trade_date=date.fromisoformat(trade_date),
        operation_type=operation_type,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION
        if operation_type == Transaction.OperationType.BUY
        else Transaction.CashFlowType.WITHDRAWAL,
        quantity=quantity,
        unit_price=net_amount / quantity,
        net_amount=net_amount,
        fee=Decimal("0"),
        currency="EUR",
        base_currency="EUR",
        base_unit_price=net_amount / quantity,
        base_net_amount=net_amount,
        base_fee=Decimal("0"),
    )
    return section, account, instrument


@pytest.mark.django_db(transaction=True)
def test_fund_performance_uses_market_history_and_filters_by_account(
    traded_context: tuple[APIClient, User], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, user = traded_context
    funds_section = section_for(user.memberships.get().workspace, "funds")
    created = client.post(
        section_url(funds_section, "accounts"),
        {
            "name": "Cuenta de prueba",
            "platform": "MyInvestor",
            "importer_slug": "fund_broker",
        },
        format="json",
    )
    assert created.status_code == 201
    account_id = created.json()["id"]
    account = Account.objects.get(pk=account_id)
    source = Transaction.objects.filter(instrument__kind="fund").first()
    assert source is not None
    Transaction.objects.create(
        account=account,
        instrument=source.instrument,
        external_id="fund-performance-buy",
        trade_date="2026-01-01",
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=10,
        unit_price=10,
        net_amount=100,
        currency="EUR",
        provider_operation_type="SUSCRIPCION",
    )
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: (
            {"currency": "EUR"},
            [
                {"fecha": "2026-01-01", "precio": 10},
                {"fecha": "2026-02-01", "precio": 12},
            ],
        ),
    )

    response = client.get(
        section_url(funds_section, f"performance?account_id={account_id}&range=1y")
    )

    assert response.status_code == 200
    assert response.json() == {
        "range": "1y",
        "account_id": str(account_id),
        "base_currency": "EUR",
        "data": [
            {
                "date": "2026-01-01",
                "value": 100.0,
                "invested": 100.0,
                "pnl": 0.0,
                "pnl_percent": 0.0,
            },
            {
                "date": "2026-02-01",
                "value": 120.0,
                "invested": 100.0,
                "pnl": 20.0,
                "pnl_percent": 20.0,
            },
        ],
    }

    analysis = client.get(section_url(funds_section, f"analysis?account_id={account_id}"))
    orders = client.get(section_url(funds_section, f"transactions?account_id={account_id}"))
    assert analysis.status_code == 200
    assert len(analysis.json()["positions"]) == 1
    assert analysis.json()["realized_pnl"] == pytest.approx(0)
    assert analysis.json()["base_currency"] == "EUR"
    assert [row["account_id"] for row in orders.json()] == [account_id]


@pytest.mark.django_db(transaction=True)
def test_fund_performance_rejects_an_incomplete_custom_range(
    traded_context: tuple[APIClient, User],
) -> None:
    client, user = traded_context
    funds_section = section_for(user.memberships.get().workspace, "funds")
    response = client.get(section_url(funds_section, "performance?account_id=all&start=2026-01-01"))
    assert response.status_code == 400
    assert response.json()["error"] == "Debes indicar fecha inicial y final"


def _workspace_client(slug: str) -> tuple[Workspace, APIClient]:
    workspace = Workspace.objects.create(name=slug, slug=slug, base_currency="EUR")
    user = User.objects.create_user(email=f"{slug}@example.com", password="password123")
    WorkspaceMembership.objects.create(workspace=workspace, user=user, role="owner")
    client = APIClient()
    client.force_authenticate(user)
    session = client.session
    session["active_workspace_id"] = str(workspace.pk)
    session.save()
    return workspace, client


def _record(
    account: int,
    asset: str,
    day: str,
    operation: str,
    quantity: float,
    amount: float,
    *,
    kind: str = "fund",
    saveback: bool = False,
    provider: str = "",
) -> dict[str, object]:
    return {
        "cuenta_id": account,
        "symbol" if kind == "crypto" else "isin": asset,
        "fecha_operacion": day,
        "tipo_operacion": operation,
        "titulos": quantity,
        "importe_neto": amount,
        "es_saveback": saveback,
        "plataforma": provider,
    }


def test_same_day_records_use_uuid_id_as_deterministic_tie_breaker() -> None:
    first_id = "00000000-0000-0000-0000-000000000001"
    second_id = "00000000-0000-0000-0000-000000000002"
    rows = [
        {"id": second_id, "fecha_operacion": "2026-01-01"},
        {"id": first_id, "fecha_operacion": "2026-01-01"},
    ]

    ordered = sorted(rows, key=_record_sort_key)

    assert [row["id"] for row in ordered] == [first_id, second_id]


def test_funds_transfers_are_value_without_external_contribution() -> None:
    rows = [
        _record(1, "A", "2026-01-01", "SUSCRIPCION", 10, 100),
        _record(1, "A", "2026-01-02", "REEMB.POR TRASPASO I", 10, 120),
        _record(1, "B", "2026-01-03", "SUSCR.POR TRASPASO I", 12, 120),
    ]
    history = {
        "A": {"2026-01-01": 10, "2026-01-02": 12, "2026-01-03": 12},
        "B": {"2026-01-01": 10, "2026-01-02": 10, "2026-01-03": 10},
    }

    result = calculate_investment_performance(histories=history, records=rows, account_id=1)

    assert result[1] == {
        "fecha": "2026-01-02",
        "valor": 0.0,
        "invertido": 0.0,
        "pnl": 20.0,
        "pnl_pct": 20.0,
    }


def test_account_filter_does_not_leak_another_account() -> None:
    rows = [
        _record(1, "A", "2026-01-01", "SUSCRIPCION", 1, 100),
        _record(2, "A", "2026-01-01", "SUSCRIPCION", 1, 900),
    ]

    result = calculate_investment_performance(
        records=rows,
        histories={"A": {"2026-01-01": 110}},
        account_id=1,
    )

    assert result[0]["invertido"] == 100.0
    assert result[0]["valor"] == 110.0


def test_stock_split_is_applied_only_after_its_effective_date() -> None:
    rows = [_record(1, "A", "2026-01-01", "Compra", 10, 100, kind="stock")]
    result = calculate_investment_performance(
        records=rows,
        histories={"A": {"2026-01-01": 10, "2026-01-02": 5}},
        kind="stock",
        splits=[{"isin": "A", "fecha": "2026-01-02", "ratio": 2}],
    )

    assert [point["valor"] for point in result] == [100.0, 100.0]


def test_stock_saveback_has_zero_cost_only_when_requested() -> None:
    rows = [
        _record(
            1,
            "A",
            "2026-01-01",
            "Compra",
            1,
            10,
            kind="stock",
            saveback=True,
            provider="Trade Republic",
        )
    ]
    history = {"A": {"2026-01-01": 12}}

    counted = calculate_investment_performance(records=rows, histories=history, kind="stock")
    ignored = calculate_investment_performance(
        records=rows,
        histories=history,
        kind="stock",
        ignore_savebacks=True,
    )

    assert counted[0]["invertido"] == 10.0
    assert ignored[0]["invertido"] == 0.0
    assert ignored[0]["valor"] == 12.0


def test_stock_saveback_from_another_provider_keeps_its_cost() -> None:
    rows = [
        _record(
            1,
            "A",
            "2026-01-01",
            "Compra",
            1,
            10,
            kind="stock",
            saveback=True,
            provider="Broker Demo",
        )
    ]

    result = calculate_investment_performance(
        records=rows,
        histories={"A": {"2026-01-01": 12}},
        kind="stock",
        ignore_savebacks=True,
    )

    assert result[0]["invertido"] == 10.0


def test_crypto_uses_stored_net_amount_once_including_fee() -> None:
    rows = [_record(1, "BTC", "2026-01-01", "Compra", 1, 101, kind="crypto")]
    rows[0]["comision"] = 1

    result = calculate_investment_performance(
        records=rows,
        histories={"BTC": {"2026-01-01": 110}},
        kind="crypto",
    )

    assert result[0]["invertido"] == 101.0
    assert result[0]["pnl"] == 9.0


@pytest.mark.parametrize("kind, asset", [("stock", "A"), ("crypto", "BTC")])
def test_profitable_partial_and_full_sales_keep_realized_pnl(kind: str, asset: str) -> None:
    operation = "Compra"
    sell = "Venta"
    rows = [
        _record(1, asset, "2026-01-01", operation, 2, 100, kind=kind),
        _record(1, asset, "2026-01-02", sell, 1, 60, kind=kind),
        _record(1, asset, "2026-01-03", sell, 1, 70, kind=kind),
    ]

    result = calculate_investment_performance(
        records=rows,
        histories={asset: {"2026-01-01": 50, "2026-01-02": 60}},
        kind=kind,
    )

    assert result[1]["pnl"] == 20.0
    assert result[2]["valor"] == 0.0
    assert result[2]["invertido"] == 0.0
    assert result[2]["pnl"] == 30.0
    assert result[2]["pnl_pct"] == 30.0


@pytest.mark.parametrize("kind, asset", [("stock", "A"), ("crypto", "BTC")])
def test_loss_on_full_sale_uses_gross_contribution_percentage(kind: str, asset: str) -> None:
    rows = [
        _record(1, asset, "2026-01-01", "Compra", 1, 100, kind=kind),
        _record(1, asset, "2026-01-03", "Venta", 1, 80, kind=kind),
    ]
    if kind == "crypto":
        rows[1]["comision"] = 2

    result = calculate_investment_performance(
        records=rows,
        histories={asset: {"2026-01-01": 100, "2026-01-02": 90}},
        kind=kind,
    )

    assert result[-1]["fecha"] == "2026-01-03"
    assert result[-1]["valor"] == 0.0
    assert result[-1]["pnl"] == -20.0
    assert result[-1]["pnl_pct"] == -20.0


def test_two_account_fund_transfer_has_no_permanent_account_cash() -> None:
    rows = [
        _record(1, "A", "2026-01-01", "SUSCRIPCION", 10, 100),
        _record(1, "A", "2026-01-02", "REEMB.POR TRASPASO I", 10, 120),
        _record(2, "B", "2026-01-03", "SUSCR.POR TRASPASO I", 12, 120),
    ]
    history = {
        "A": {"2026-01-01": 10, "2026-01-02": 12, "2026-01-03": 12},
        "B": {"2026-01-01": 10, "2026-01-02": 10, "2026-01-03": 10},
    }

    source = calculate_investment_performance(records=rows, histories=history, account_id=1)
    destination = calculate_investment_performance(records=rows, histories=history, account_id=2)
    household = calculate_investment_performance(records=rows, histories=history)

    assert source[-1]["valor"] == 0.0
    assert source[-1]["pnl"] == 20.0
    assert destination[-1]["valor"] == 120.0
    assert destination[-1]["pnl"] == 0.0
    assert household[-1]["valor"] == 120.0
    assert household[-1]["pnl"] == 20.0


def test_missing_instrument_history_does_not_hide_available_assets() -> None:
    rows = [
        _record(1, "A", "2026-01-01", "Compra", 1, 100, kind="stock"),
        _record(1, "MISSING", "2026-01-01", "Compra", 1, 50, kind="stock"),
    ]

    result = calculate_investment_performance(
        records=rows,
        histories={"A": {"2026-01-01": 110}, "MISSING": {}},
        kind="stock",
    )

    assert result[0]["valor"] == 110.0
    assert result[0]["invertido"] == 150.0


def test_staggered_histories_forward_fill_without_using_future_prices() -> None:
    rows = [
        _record(1, "A", "2026-01-01", "Compra", 1, 100, kind="stock"),
        _record(1, "B", "2026-01-02", "Compra", 1, 100, kind="stock"),
    ]

    result = calculate_investment_performance(
        records=rows,
        histories={
            "A": {"2026-01-01": 100, "2026-01-03": 120},
            "B": {"2026-01-02": 100, "2026-01-03": 110},
        },
        kind="stock",
    )

    assert [point["valor"] for point in result] == [100.0, 200.0, 230.0]


def test_unsupported_kind_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported investment kind"):
        calculate_investment_performance([], {}, kind="bond")


@pytest.mark.django_db
def test_canonical_endpoint_serves_all_kinds_and_removes_legacy_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-api")
    funds_sec, fund_account, _ = _seed_section_position(
        workspace, "funds", kind=Instrument.Kind.FUND, identity="FUND"
    )
    stocks_sec, _, _ = _seed_section_position(
        workspace, "stocks_etfs", kind=Instrument.Kind.STOCK, identity="STOCK"
    )
    crypto_sec, _, _ = _seed_section_position(
        workspace, "crypto", kind=Instrument.Kind.CRYPTO, identity="BTC"
    )
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda instrument: instrument.kind)
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda _ticker, **_kwargs: ({"currency": "EUR"}, [{"fecha": "2026-01-01", "precio": 110}]),
    )
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    for section in (funds_sec, stocks_sec, crypto_sec):
        response = client.get(section_url(section, "performance"))
        assert response.status_code == 200
        assert set(response.json()) == {"range", "account_id", "base_currency", "data"}
        assert response.json()["base_currency"] == workspace.base_currency
        assert response.json()["data"][0]["value"] == 110.0

    alias = client.get("/api/account-performance")
    assert alias.status_code == 404
    canonical_account = client.get(
        section_url(funds_sec, f"performance?account_id={fund_account.pk}")
    )
    assert canonical_account.status_code == 200
    assert canonical_account.json()["account_id"] == str(fund_account.pk)


@pytest.mark.django_db
def test_performance_rejects_wrong_kind_foreign_accounts_and_invalid_ranges() -> None:
    workspace, client = _workspace_client("performance-isolation")
    funds_section = section_for(workspace, "funds")
    stocks_section = section_for(workspace, "stocks_etfs")
    stock_account = Account.objects.create(
        workspace=workspace,
        section=stocks_section,
        tracking_mode=Account.TrackingMode.TRADED,
        name="Stocks",
        kind=Account.Kind.STOCKS,
        currency="EUR",
        external_id="legacy:stocks:7",
    )
    foreign = Workspace.objects.create(name="Foreign", slug="performance-foreign")
    foreign_funds = section_for(foreign, "funds")
    foreign_account = Account.objects.create(
        workspace=foreign,
        section=foreign_funds,
        tracking_mode=Account.TrackingMode.TRADED,
        name="Funds",
        kind=Account.Kind.FUNDS,
        currency="EUR",
        external_id="legacy:funds:8",
    )
    savings_section = section_for(workspace, "savings")

    wrong_kind = client.get(
        section_url(funds_section, f"performance?account_id={stock_account.pk}")
    )
    foreign_response = client.get(
        section_url(funds_section, f"performance?account_id={foreign_account.pk}")
    )
    invalid_account = client.get(section_url(funds_section, "performance?account_id=not-a-uuid"))
    incomplete = client.get(section_url(funds_section, "performance?start=2026-01-01"))
    reversed_range = client.get(
        section_url(funds_section, "performance?start=2026-02-01&end=2026-01-01")
    )
    wrong_engine = client.get(section_url(savings_section, "performance"))

    assert wrong_kind.status_code == 404
    assert foreign_response.status_code == 404
    assert invalid_account.status_code == 400
    assert incomplete.status_code == 400
    assert reversed_range.status_code == 400
    assert wrong_engine.status_code == 400


@pytest.mark.django_db
def test_custom_bounds_are_inclusive_and_history_uses_point_date_fx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-custom")
    funds_section, _, _ = _seed_section_position(
        workspace, "funds", kind=Instrument.Kind.FUND, identity="FUND"
    )
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda _instrument: "FUND")
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: (
            {"currency": "USD"},
            [
                {"fecha": "2026-01-01", "precio": 100},
                {"fecha": "2026-02-01", "precio": 110},
                {"fecha": "2026-03-01", "precio": 120},
            ],
        ),
    )
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(
                Decimal("0.9") if value == date(2026, 1, 1) else Decimal("0.8"),
                value,
                "test",
            )
            for value in dates
        },
    )

    response = client.get(section_url(funds_section, "performance?start=2026-01-01&end=2026-02-01"))

    assert response.status_code == 200
    assert response.json()["range"] == "2026-01-01_2026-02-01"
    assert response.json()["data"] == [
        {
            "date": "2026-01-01",
            "value": 90.0,
            "invested": 100.0,
            "pnl": -10.0,
            "pnl_percent": -10.0,
        },
        {
            "date": "2026-02-01",
            "value": 88.0,
            "invested": 100.0,
            "pnl": -12.0,
            "pnl_percent": -12.0,
        },
    ]


@pytest.mark.django_db
def test_named_range_bounds_exclude_old_and_future_transactions_but_keep_terminal_sale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-named-bounds")
    funds_section, account, instrument = _seed_section_position(
        workspace, "funds", kind=Instrument.Kind.FUND, identity="FUND", trade_date="2025-01-01"
    )
    for day, op, amount in (
        ("2026-08-22", Transaction.OperationType.SELL, Decimal("130")),
        ("2026-08-24", Transaction.OperationType.BUY, Decimal("200")),
    ):
        Transaction.objects.create(
            account=account,
            instrument=instrument,
            trade_date=date.fromisoformat(day),
            operation_type=op,
            cash_flow_type=Transaction.CashFlowType.WITHDRAWAL
            if op == Transaction.OperationType.SELL
            else Transaction.CashFlowType.CONTRIBUTION,
            quantity=Decimal("1"),
            unit_price=amount,
            net_amount=amount,
            fee=Decimal("0"),
            currency="EUR",
            base_currency="EUR",
            base_unit_price=amount,
            base_net_amount=amount,
            base_fee=Decimal("0"),
        )
    monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 8, 23))
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda _instrument: "FUND")
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: (
            {"currency": "EUR"},
            [{"fecha": "2026-02-24", "precio": 120}],
        ),
    )
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    response = client.get(section_url(funds_section, "performance?range=6m"))

    assert response.status_code == 200
    assert [point["date"] for point in response.json()["data"]] == [
        "2026-02-24",
        "2026-08-22",
    ]
    assert response.json()["data"][-1]["value"] == 0.0
    assert response.json()["data"][-1]["pnl"] == 30.0


@pytest.mark.django_db
def test_transient_history_failure_retries_on_next_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-failure")
    funds_section, _, _ = _seed_section_position(
        workspace, "funds", kind=Instrument.Kind.FUND, identity="FUND"
    )
    calls: list[int] = []
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda _instrument: "FUND")

    def chart(*_args: object, **_kwargs: object) -> tuple[dict[str, str], list[dict[str, object]]]:
        calls.append(1)
        if len(calls) == 1:
            raise MarketDataError("temporary")
        return {"currency": "EUR"}, [{"fecha": "2026-01-01", "precio": 110}]

    monkeypatch.setattr(performance_views, "yahoo_chart", chart)
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    first = client.get(section_url(funds_section, "performance"))
    second = client.get(section_url(funds_section, "performance"))

    assert first.json()["data"] == []
    assert second.json()["data"][0]["value"] == 110.0
    assert len(calls) == 2


@pytest.mark.django_db
def test_successful_history_is_reloaded_after_cache_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-history-refresh")
    funds_section, _, instrument = _seed_section_position(
        workspace, "funds", kind=Instrument.Kind.FUND, identity="FUND"
    )
    calls: list[int] = []
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda _instrument: "FUND")

    def chart(*_args: object, **_kwargs: object) -> tuple[dict[str, str], list[dict[str, object]]]:
        calls.append(1)
        return {"currency": "EUR"}, [{"fecha": "2026-01-01", "precio": 100 + len(calls) * 10}]

    monkeypatch.setattr(performance_views, "yahoo_chart", chart)
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    query = "performance?start=2026-01-01&end=2026-02-01"
    first = client.get(section_url(funds_section, query))
    warm = client.get(section_url(funds_section, query))
    assert warm.json() == first.json()
    assert len(calls) == 1
    invalidate_instrument_chart_cache(instrument.pk)
    second = client.get(section_url(funds_section, query))

    assert first.json()["data"][0]["value"] == 110.0
    assert second.json()["data"][0]["value"] == 120.0
    assert len(calls) == 2


@pytest.mark.django_db
def test_transient_ticker_discovery_failure_retries_on_next_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-ticker-failure")
    funds_section, _, _ = _seed_section_position(
        workspace, "funds", kind=Instrument.Kind.FUND, identity="FUND"
    )
    discoveries: list[int] = []

    def ticker(_instrument: object) -> str:
        discoveries.append(1)
        if len(discoveries) == 1:
            raise MarketDataError("temporary ticker failure")
        return "FUND"

    monkeypatch.setattr(performance_views, "yahoo_ticker", ticker)
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: ({"currency": "EUR"}, [{"fecha": "2026-01-01", "precio": 110}]),
    )
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    first = client.get(section_url(funds_section, "performance"))
    second = client.get(section_url(funds_section, "performance"))

    assert first.json()["data"] == []
    assert second.json()["data"][0]["value"] == 110.0
    assert len(discoveries) == 2


@pytest.mark.django_db
def test_performance_recalculates_after_stock_split_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, client = _workspace_client("performance-split-cache")
    stocks_section, _, instrument = _seed_section_position(
        workspace, "stocks_etfs", kind=Instrument.Kind.STOCK, identity="STOCK"
    )
    calculations: list[int] = []
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda _instrument: "STOCK")
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: ({"currency": "EUR"}, [{"fecha": "2026-01-01", "precio": 110}]),
    )
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    def calculate(*_args: Any, **_kwargs: Any) -> list[PerformanceValuation]:
        calculations.append(1)
        value = Decimal(len(calculations))
        return [PerformanceValuation("2026-01-01", value, Decimal("100"), value, Decimal("100"))]

    monkeypatch.setattr(section_traded_queries, "investment_performance_valuations", calculate)

    first = client.get(section_url(stocks_section, "performance"))
    assert first.status_code == 200
    assert first.json()["data"][0]["value"] == 1

    response = client.post(
        section_url(stocks_section, "splits"),
        {
            "instrument_id": str(instrument.pk),
            "effective_date": "2026-02-01",
            "ratio": 2,
        },
        format="json",
    )

    assert response.status_code == 200
    second = client.get(section_url(stocks_section, "performance"))
    assert second.status_code == 200
    assert second.json()["data"][0]["value"] == 2
    assert len(calculations) == 2


@pytest.mark.django_db
def test_performance_carries_prior_close_across_window_boundary_holiday(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Assets closed on window_start (e.g. EU holiday while US trades) use their prior close."""
    workspace, client = _workspace_client("performance-boundary-holiday")
    funds_section, _, us_fund = _seed_section_position(
        workspace,
        "funds",
        kind=Instrument.Kind.FUND,
        identity="US0000000001",
        trade_date="2025-06-01",
        quantity=Decimal("10"),
        net_amount=Decimal("100"),
    )
    _, _, eu_fund = _seed_section_position(
        workspace,
        "funds",
        kind=Instrument.Kind.FUND,
        identity="EU0000000002",
        trade_date="2025-06-01",
        quantity=Decimal("10"),
        net_amount=Decimal("900"),
    )
    MarketPrice.objects.create(
        instrument=eu_fund,
        quoted_at=datetime(2025, 12, 23, 0, 0, tzinfo=UTC),
        granularity=MarketPrice.Granularity.DAY,
        close=Decimal("95"),
        currency="EUR",
        source="yahoo",
    )

    monkeypatch.setattr(
        performance_views,
        "yahoo_ticker",
        lambda inst: "USFUND" if inst.pk == us_fund.pk else "EUFUND",
    )

    def fake_chart(ticker: str, **_kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if ticker == "USFUND":
            return (
                {"currency": "EUR"},
                [
                    {"fecha": "2025-12-26", "precio": 11},
                    {"fecha": "2025-12-29", "precio": 11.2},
                ],
            )
        return (
            {"currency": "EUR"},
            [
                {"fecha": "2025-12-29", "precio": 96},
            ],
        )

    monkeypatch.setattr(performance_views, "yahoo_chart", fake_chart)
    monkeypatch.setattr(
        performance_views,
        "rates_to_base",
        lambda _quote, _base, dates, **_kwargs: {
            value: FxConversion(Decimal("1"), value, "test") for value in dates
        },
    )

    response = client.get(
        section_url(funds_section, "performance"),
        {"start": "2025-12-26", "end": "2025-12-29"},
    )
    assert response.status_code == 200
    points = response.json()["data"]
    assert [point["date"] for point in points] == ["2025-12-26", "2025-12-29"]
    # 2025-12-26 carries EU fund's 2025-12-23 close (10*95 = 950) + US fund (10*11 = 110) = 1060
    assert points[0]["value"] == 1060.0
    assert points[0]["invested"] == 1000.0
    # 2025-12-29 uses both fresh closes: 10*96 + 10*11.2 = 1072
    assert points[1]["value"] == 1072.0
    assert points[1]["invested"] == 1000.0
