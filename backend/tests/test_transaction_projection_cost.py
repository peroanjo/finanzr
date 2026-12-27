"""HTTP regression coverage for transaction calculation projections."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from apps.accounts.models import Account, FinancialProvider
from apps.api import performance_views, sharing
from apps.api.transaction_projection import _transaction_calculation_row
from apps.api.transaction_queries import transaction_calculation_rows, transaction_queryset
from apps.common.models import SummaryPreference
from apps.market_data import fx, yahoo
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    StockSplit,
    WorkspaceFxOverride,
)
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory

from tests.section_helpers import section_for, section_url

pytestmark = pytest.mark.django_db

_TRADED_SOURCES = ["funds", "stocks", "crypto"]


@pytest.fixture(autouse=True)
def _forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail(f"Unexpected market-data network call: args={args!r}, kwargs={kwargs!r}")

    monkeypatch.setattr(fx, "yahoo_chart", fail)
    monkeypatch.setattr(performance_views, "yahoo_chart", fail)
    for name in ("quote_price", "chart", "search"):
        monkeypatch.setattr(yahoo, name, fail)


def _get_json(client: APIClient, endpoint: str) -> Any:
    response = client.get(endpoint)
    assert response.status_code == 200, (endpoint, response.content[:300])
    return response.json()


def _get_counted_json(
    client: APIClient, endpoint: str, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, int]:
    instantiated = 0
    original_init = Transaction.__init__

    def count_init(self: Transaction, *args: Any, **kwargs: Any) -> None:
        nonlocal instantiated
        instantiated += 1
        original_init(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Transaction, "__init__", count_init)
        payload = _get_json(client, endpoint)
    return payload, instantiated


@pytest.mark.parametrize(
    ("target", "value_path", "expected_value"),
    [
        ("overview", ("summary", "net_worth"), 330),
        ("portfolio", ("total",), 330),
        ("funds:analysis", ("positions", 0, "current_value"), 110),
        ("stocks_etfs:analysis", ("positions", 0, "current_value"), 110),
        ("crypto:analysis", ("positions", 0, "current_value"), 110),
        ("funds:performance", ("data", -1, "value"), 110),
    ],
)
def test_calculation_endpoints_do_not_instantiate_transactions(
    traded_context: tuple[APIClient, User],
    monkeypatch: pytest.MonkeyPatch,
    target: str,
    value_path: tuple[str | int, ...],
    expected_value: int,
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    funds = section_for(workspace, "funds", include_in_net_worth=True)
    stocks = section_for(workspace, "stocks_etfs", include_in_net_worth=True)
    crypto = section_for(workspace, "crypto", include_in_net_worth=True)
    sections = {"funds": funds, "stocks_etfs": stocks, "crypto": crypto}
    if target == "overview":
        endpoint = "/api/overview"
    elif target == "portfolio":
        endpoint = "/api/portfolio-analysis"
    else:
        template_key, suffix = target.split(":", 1)
        endpoint = section_url(
            sections[template_key],
            "performance?account_id=all&range=1y" if suffix == "performance" else suffix,
        )
    if target.endswith(":performance"):
        monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 1, 31))
        monkeypatch.setattr(
            performance_views,
            "yahoo_chart",
            lambda *args, **kwargs: ({"currency": "EUR"}, [{"fecha": "2026-01-31", "precio": 11}]),
        )

    payload, instantiated = _get_counted_json(client, endpoint, monkeypatch)
    for key in value_path:
        payload = payload[key]
    assert payload == expected_value
    assert instantiated == 0, f"{endpoint} instantiated {instantiated} Transaction models"


def test_projected_splits_savebacks_transfers_and_names(
    traded_context: tuple[APIClient, User],
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    funds_section = section_for(workspace, "funds", include_in_net_worth=True)
    stocks_section = section_for(workspace, "stocks_etfs", include_in_net_worth=True)
    section_for(workspace, "crypto", include_in_net_worth=True)
    stock = Transaction.objects.get(external_id="SYNTH-STOCK-BUY-001")
    fund = Transaction.objects.get(external_id="SYNTH-FUND-BUY-001")
    StockSplit.objects.filter(instrument=stock.instrument).update(effective_date=date(2026, 1, 20))
    legacy_name = "Synthetic Legacy Stock"
    Transaction.objects.create(
        account=stock.account,
        instrument=stock.instrument,
        trade_date=date(2026, 1, 25),
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=1,
        unit_price=20,
        net_amount=20,
        base_net_amount=20,
        currency="EUR",
        base_currency="EUR",
        is_saveback=True,
        raw_metadata={"legacy_name": legacy_name},
    )
    target = Instrument.objects.create(
        kind=Instrument.Kind.FUND, name="Synthetic Transfer Target", quote_currency="EUR"
    )
    InstrumentIdentifier.objects.create(
        instrument=target, scheme=InstrumentIdentifier.Scheme.ISIN, value="SYNTH-FUND-002"
    )
    MarketPrice.objects.create(
        instrument=target,
        quoted_at=datetime(2026, 1, 31, 12, tzinfo=UTC),
        granularity=MarketPrice.Granularity.SPOT,
        close=30,
        currency="EUR",
        source="synthetic-fixture",
    )
    for instrument, operation, quantity, unit_price in (
        (fund.instrument, Transaction.OperationType.TRANSFER_OUT, 4, Decimal("12.50")),
        (target, Transaction.OperationType.TRANSFER_IN, 2, Decimal("25")),
    ):
        Transaction.objects.create(
            account=fund.account,
            instrument=instrument,
            trade_date=date(2026, 1, 23),
            settlement_date=date(2026, 1, 27),
            operation_type=operation,
            cash_flow_type=Transaction.CashFlowType.INTERNAL,
            quantity=quantity,
            unit_price=unit_price,
            net_amount=50,
            base_net_amount=50,
            currency="EUR",
            base_currency="EUR",
        )

    # Two purchased shares split into four, plus one saveback share, at EUR 55 each.
    (stock_position,) = _get_json(client, section_url(stocks_section, "analysis"))["positions"]
    assert stock_position["name"] == stock.instrument.name
    assert stock_position["quantity"] == 5
    assert stock_position["current_value"] == 275

    # Six source units at EUR 11 and two target units at EUR 30.
    fund_payload = _get_json(client, section_url(funds_section, "analysis"))
    assert {
        row["instrument_id"]: (row["quantity"], row["cost"], row["current_value"])
        for row in fund_payload["positions"]
    } == {str(fund.instrument_id): (6, 60, 66), str(target.pk): (2, 50, 60)}
    assert fund_payload["realized_pnl"] == 10

    portfolio = _get_json(client, "/api/portfolio-analysis")
    assert {row["identificador"]: row["valor"] for row in portfolio["items"]} == {
        "SYNTH-FUND-001": 66,
        "SYNTH-FUND-002": 60,
        "SYNTH-STOCK-001": 275,
        "BTC": 110,
    }
    (stock_item,) = [row for row in portfolio["items"] if row["origen"] == "stock"]
    assert stock_item["nombre"] == legacy_name
    assert portfolio["total"] == 511

    overview = _get_json(client, "/api/overview")
    (month,) = overview["history"]
    assert [month["source_totals"][key] for key in _TRADED_SOURCES] == [126, 275, 110]
    assert [month["source_contributions"][key] for key in _TRADED_SOURCES] == [100, 100, 100]
    assert month["inv_aportes"] == 300
    assert overview["summary"]["net_worth"] == 511


def test_shared_overview_uses_account_owners_fx_rate_for_missing_base_amount(
    api_session: tuple[APIClient, User], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, user = api_session
    reporting_workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(
        user=user, workspace=reporting_workspace, included_sources=["stocks"]
    )
    owner_workspace = Workspace.objects.create(
        name="Synthetic Account Owner", slug="synthetic-account-owner", base_currency="EUR"
    )
    account = Account.objects.create(
        workspace=owner_workspace, name="Synthetic Shared Broker", kind=Account.Kind.STOCKS
    )
    AssetShare.objects.create(target=reporting_workspace, account=account)
    instrument = Instrument.objects.create(
        kind=Instrument.Kind.STOCK, name="Synthetic USD Stock", quote_currency="USD"
    )
    InstrumentIdentifier.objects.create(
        instrument=instrument, scheme=InstrumentIdentifier.Scheme.ISIN, value="SYNTH-STOCK-FX"
    )
    trade_date = date(2026, 1, 15)
    Transaction.objects.create(
        account=account,
        instrument=instrument,
        trade_date=trade_date,
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=2,
        unit_price=50,
        net_amount=100,
        base_net_amount=None,
        currency="USD",
        base_currency="EUR",
    )
    for workspace, rate in (
        (owner_workspace, Decimal("0.75")),
        (reporting_workspace, Decimal("0.50")),
    ):
        WorkspaceFxOverride.objects.create(
            workspace=workspace,
            quote_currency="USD",
            base_currency="EUR",
            rate_date=trade_date,
            rate=rate,
        )

    overview, instantiated = _get_counted_json(client, "/api/overview", monkeypatch)

    # With no quote, Overview values the holding at its converted cost of USD 100 × 0.75.
    (month,) = overview["history"]
    assert month["source_totals"]["stocks"] == 75
    assert month["source_contributions"]["stocks"] == 75
    assert overview["summary"]["net_worth"] == 75
    assert instantiated == 0, f"Shared Overview instantiated {instantiated} Transaction models"


def test_same_day_mixed_trades_follow_deterministic_order(
    traded_context: tuple[APIClient, User],
) -> None:
    client, user = traded_context
    stocks_section = section_for(user.memberships.get().workspace, "stocks_etfs")
    stock = Transaction.objects.get(external_id="SYNTH-STOCK-BUY-001")
    Transaction.objects.filter(instrument=stock.instrument).delete()
    StockSplit.objects.filter(instrument=stock.instrument).delete()

    # Insert out of order: t3 has smaller pk but later created_at; t1 and t2 share created_at
    # so pk breaks their tie (t1 before t2), and created_at puts t3 last.
    same_day = date(2026, 1, 20)
    t3 = Transaction.objects.create(
        id=UUID(int=1),
        account=stock.account,
        instrument=stock.instrument,
        trade_date=same_day,
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=5,
        unit_price=30,
        net_amount=150,
        base_net_amount=150,
        currency="EUR",
        base_currency="EUR",
    )
    t2 = Transaction.objects.create(
        id=UUID(int=3),
        account=stock.account,
        instrument=stock.instrument,
        trade_date=same_day,
        operation_type=Transaction.OperationType.SELL,
        cash_flow_type=Transaction.CashFlowType.WITHDRAWAL,
        quantity=5,
        unit_price=20,
        net_amount=100,
        base_net_amount=100,
        currency="EUR",
        base_currency="EUR",
    )
    t1 = Transaction.objects.create(
        id=UUID(int=2),
        account=stock.account,
        instrument=stock.instrument,
        trade_date=same_day,
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=10,
        unit_price=10,
        net_amount=100,
        base_net_amount=100,
        currency="EUR",
        base_currency="EUR",
    )
    shared_ts = datetime(2026, 1, 20, 9, 0, tzinfo=UTC)
    Transaction.objects.filter(pk__in=[t1.pk, t2.pk]).update(created_at=shared_ts)
    Transaction.objects.filter(pk=t3.pk).update(created_at=datetime(2026, 1, 20, 11, 0, tzinfo=UTC))

    # Buy 10@10 -> sell 5@20 (cost 50, realized +50) -> buy 5@30 (remaining cost 50 + 150 = 200).
    (position,) = _get_json(client, section_url(stocks_section, "analysis"))["positions"]
    assert position["quantity"] == 10
    assert position["cost"] == 200
    assert position["realized_pnl"] == 50


def test_calculation_rows_match_legacy_fields_and_query_budget(
    traded_context: tuple[APIClient, User], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, user = traded_context
    workspace = user.memberships.get().workspace
    stock_tx = Transaction.objects.get(external_id="SYNTH-STOCK-BUY-001")
    provider = FinancialProvider.objects.create(
        slug="synth-proj-broker",
        name="Synthetic Linked Broker",
        provider_type=FinancialProvider.ProviderType.BROKER,
    )
    linked_account = Account.objects.create(
        workspace=workspace,
        name="Synthetic Linked Account",
        kind=Account.Kind.STOCKS,
        provider=provider,
        provider_label="Ignored Label",
    )
    # Competing default-venue canonical identifier that sorts before SYNTH-STOCK-001.
    InstrumentIdentifier.objects.create(
        instrument=stock_tx.instrument,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value="AA-SYNTH-CANONICAL",
        venue="",
    )
    Transaction.objects.create(
        account=linked_account,
        instrument=stock_tx.instrument,
        trade_date=date(2026, 1, 22),
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=3,
        unit_price=15,
        net_amount=45,
        fee=Decimal("1.50"),
        base_net_amount=None,
        base_unit_price=None,
        base_fee=None,
        fx_rate_to_base=None,
        fx_rate_date=None,
        fx_source="",
        currency="EUR",
        base_currency="EUR",
    )

    request = Request(APIRequestFactory().get("/api/overview"))
    monkeypatch.setattr(sharing, "workspace", lambda _request: workspace)

    expected = [
        _transaction_calculation_row(item)
        for item in transaction_queryset(request, Instrument.Kind.STOCK).order_by(
            "trade_date", "created_at", "pk"
        )
    ]
    with CaptureQueriesContext(connection) as populated_queries:
        actual = transaction_calculation_rows(request, Instrument.Kind.STOCK)
    assert actual == expected
    assert len(populated_queries) == 2
    assert {row["isin"] for row in actual} == {"AA-SYNTH-CANONICAL"}
    assert {row["plataforma"] for row in actual} == {
        "Synthetic Linked Broker",
        stock_tx.account.provider_label,
    }

    empty_account = Account.objects.create(
        workspace=workspace, name="Synthetic Empty", kind=Account.Kind.STOCKS
    )
    other_workspace = Workspace.objects.create(
        name="Synthetic Hidden", slug="synthetic-hidden", base_currency="EUR"
    )
    invisible_account = Account.objects.create(
        workspace=other_workspace, name="Synthetic Invisible", kind=Account.Kind.STOCKS
    )
    Transaction.objects.create(
        account=invisible_account,
        instrument=stock_tx.instrument,
        trade_date=date(2026, 1, 24),
        operation_type=Transaction.OperationType.BUY,
        cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
        quantity=1,
        unit_price=10,
        net_amount=10,
        base_net_amount=10,
        currency="EUR",
        base_currency="EUR",
    )

    for account in (empty_account, invisible_account):
        with CaptureQueriesContext(connection) as empty_queries:
            assert transaction_calculation_rows(request, Instrument.Kind.STOCK, account) == []
        assert len(empty_queries) == 1
