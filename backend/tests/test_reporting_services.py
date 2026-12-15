"""Workspace reporting is callable without an HTTP request."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from apps.accounts.models import Account
from apps.api.analysis_queries import asset_analysis, portfolio_report
from apps.api.overview_queries import overview_calculation
from apps.api.performance_queries import (
    PerformanceDependencies,
    PerformancePeriod,
    investment_performance_report,
)
from apps.common.models import SummaryPreference
from apps.market_data import fx
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    MarketPrice,
    WorkspaceFxOverride,
)
from apps.market_data.yahoo import MarketDataError
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership

pytestmark = pytest.mark.django_db

_TRADE_DATE = date(2026, 1, 15)
_QUOTED_AT = datetime(2026, 1, 31, 12, tzinfo=UTC)


def _workspace(slug: str) -> Workspace:
    return Workspace.objects.create(name=slug, slug=slug, base_currency="EUR")


def _account(
    workspace: Workspace, kind: str = Account.Kind.STOCKS, *, provider: str = ""
) -> Account:
    return Account.objects.create(
        workspace=workspace, kind=kind, name=f"Synthetic {kind}", provider_label=provider
    )


def _instrument(kind: str, identity: str, *, currency: str = "EUR") -> Instrument:
    item = Instrument.objects.create(kind=kind, name=identity, quote_currency=currency)
    InstrumentIdentifier.objects.create(
        instrument=item,
        scheme=(
            InstrumentIdentifier.Scheme.CRYPTO_SYMBOL
            if kind == Instrument.Kind.CRYPTO
            else InstrumentIdentifier.Scheme.ISIN
        ),
        value=identity,
    )
    return item


def _buy(
    account: Account,
    instrument: Instrument,
    *,
    currency: str = "EUR",
    saveback: bool = False,
    trade_date: date = _TRADE_DATE,
) -> Transaction:
    return Transaction.objects.create(
        account=account,
        instrument=instrument,
        trade_date=trade_date,
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("1"),
        unit_price=Decimal("100"),
        net_amount=Decimal("100"),
        base_net_amount=Decimal("100") if currency == "EUR" else None,
        currency=currency,
        base_currency="EUR",
        is_saveback=saveback,
    )


def _price(instrument: Instrument, *, close: str = "125", currency: str = "EUR") -> None:
    MarketPrice.objects.create(
        instrument=instrument,
        quoted_at=_QUOTED_AT,
        close=Decimal(close),
        currency=currency,
        granularity=MarketPrice.Granularity.SPOT,
        source="synthetic",
    )


def test_overview_uses_shared_owner_fx_and_excludes_an_instrument_with_missing_fx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = _workspace("synthetic-owner")
    shared = _workspace("synthetic-shared")
    user = User.objects.create_user(email="synthetic-viewer@example.com")
    WorkspaceMembership.objects.create(workspace=shared, user=user, role="viewer")
    SummaryPreference.objects.create(user=user, workspace=shared, included_sources=["stocks"])
    visible = _account(owner)
    AssetShare.objects.create(target=shared, account=visible)

    shared_stock = _instrument(Instrument.Kind.STOCK, "SYNTH-SHARED", currency="USD")
    _buy(visible, shared_stock, currency="USD")
    _buy(visible, shared_stock, saveback=True)
    _price(shared_stock, currency="USD")
    for scope, rate in ((owner, "0.8"), (shared, "0.5")):
        for rate_date in (_TRADE_DATE, _QUOTED_AT.date()):
            WorkspaceFxOverride.objects.create(
                workspace=scope,
                quote_currency="USD",
                base_currency="EUR",
                rate_date=rate_date,
                rate=Decimal(rate),
            )

    incomplete = _instrument(Instrument.Kind.STOCK, "SYNTH-MISSING-FX")
    _buy(visible, incomplete)
    _price(incomplete, close="500")
    Transaction.objects.create(
        account=visible,
        instrument=incomplete,
        trade_date=date(2026, 2, 1),
        operation_type=Transaction.OperationType.SELL,
        quantity=Decimal("1"),
        net_amount=Decimal("80"),
        currency="CHF",
        base_currency="EUR",
    )
    private = _instrument(Instrument.Kind.STOCK, "SYNTH-PRIVATE")
    _buy(_account(owner), private)
    _price(private, close="700")

    def unavailable(ticker: str, **_kwargs: Any) -> Any:
        assert ticker in {"CHFEUR=X", "EURCHF=X"}
        raise MarketDataError("Synthetic missing FX")

    monkeypatch.setattr(fx, "yahoo_chart", unavailable)

    summary, history = overview_calculation(shared, user)

    assert summary["summary_sources"] == ["stocks"]
    assert summary["net_worth"] == 200
    assert len(history) == 1
    assert history[0]["total"] == 200
    assert history[0]["source_contributions"]["stocks"] == 80


def test_asset_and_portfolio_reports_use_workspace_accounts_and_saveback_policy() -> None:
    workspace = _workspace("synthetic-analysis")
    other = _workspace("synthetic-analysis-private")
    stock = _instrument(Instrument.Kind.STOCK, "SYNTH-STOCK")
    trade_republic = _account(workspace, provider="Synthetic Trade Republic")
    unrelated_provider = _account(workspace, provider="Synthetic Broker")
    private = _account(other)
    for account in (trade_republic, unrelated_provider, private):
        _buy(account, stock, saveback=True)
    _price(stock)

    for kind, account_kind in (("fund", Account.Kind.FUNDS), ("crypto", Account.Kind.CRYPTO)):
        item = _instrument(kind, f"SYNTH-{kind.upper()}")
        _buy(_account(workspace, account_kind), item)
        _price(item)
        payload = asset_analysis(workspace, kind)
        if kind == "fund":
            assert isinstance(payload, dict)
            assert payload["realized_pnl"] == 0
            payload = payload["positions"]
        assert isinstance(payload, list)
        assert [row["current_value"] for row in payload] == [125]

    for ignore, expected_cost in ((False, 100), (True, 0)):
        rows = asset_analysis(workspace, "stock", trade_republic, ignore_savebacks=ignore)
        assert isinstance(rows, list)
        assert [(row["quantity"], row["cost"], row["current_value"]) for row in rows] == [
            (1, expected_cost, 125)
        ]
        rows = asset_analysis(workspace, "stock", ignore_savebacks=ignore)
        assert isinstance(rows, list)
        assert [(row["quantity"], row["cost"]) for row in rows] == [(2, 100 + expected_cost)]
        report = portfolio_report(workspace, ignore_savebacks=ignore)
        assert report["total"] == 500
        assert {row["origen"] for row in report["items"]} == {"fund", "stock", "crypto"}
        assert all(row["peso"] == 0.25 for row in report["items"])

    assert asset_analysis(workspace, "stock", private) == []


def test_performance_report_uses_workspace_and_mocked_yahoo_chart() -> None:
    workspace = _workspace("synthetic-performance")
    account = _account(workspace, provider="Synthetic Trade Republic")
    stock = _instrument(Instrument.Kind.STOCK, "SYNTH-PERFORMANCE")
    InstrumentIdentifier.objects.create(
        instrument=stock, scheme=InstrumentIdentifier.Scheme.YAHOO, value="SYNTH-PERF-EUR"
    )
    _buy(account, stock, saveback=True)
    _buy(account, stock, trade_date=date(2026, 2, 10))
    _buy(_account(_workspace("synthetic-performance-private")), stock)
    start, end = _TRADE_DATE, _QUOTED_AT.date()
    period = PerformancePeriod("custom", start, end)

    def chart(ticker: str, **kwargs: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        assert ticker == "SYNTH-PERF-EUR"
        assert kwargs == {
            "range_name": "1y",
            "interval": "1d",
            "start": start.isoformat(),
            "end": end.isoformat(),
        }
        return {"currency": "EUR"}, [{"fecha": end.isoformat(), "precio": 125}]

    dependencies = PerformanceDependencies(yahoo_chart=chart)
    for ignore, invested, pnl, percent in ((False, 100, 25, 25), (True, 0, 125, 0)):
        report = investment_performance_report(
            workspace, "stock", period=period, ignore_savebacks=ignore, dependencies=dependencies
        )
        assert report == {
            "range": f"{start}_{end}",
            "account_id": "all",
            "base_currency": "EUR",
            "data": [
                {
                    "date": end.isoformat(),
                    "value": 125,
                    "invested": invested,
                    "pnl": pnl,
                    "pnl_percent": percent,
                }
            ],
        }
