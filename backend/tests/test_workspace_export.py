from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

import pytest
from apps.accounts.models import Account, AccountSnapshot
from apps.api import report_fx
from apps.market_data.fx import CurrencyConversionError, FxConversion
from apps.market_data.fx import rate_to_base as real_rate_to_base
from apps.market_data.models import (
    FxRate,
    Instrument,
    MarketPrice,
    StockSplit,
    WorkspaceFxOverride,
    WorkspaceInstrument,
    WorkspaceMarketPriceOverride,
)
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def _create_section(client: APIClient, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/api/sections", payload, format="json")
    assert response.status_code == 201, response.json()
    return cast(dict[str, Any], response.json())


@pytest.mark.django_db(transaction=True)
def test_workspace_export_v5_includes_sections_accounts_snapshots_projects_and_preferences(
    api_session: tuple[APIClient, User],
) -> None:
    client, _user = api_session

    savings_section = _create_section(client, {"template_key": "savings", "name": "Savings"})
    archived_section = _create_section(
        client, {"template_key": "investment_accounts", "name": "Archived Balances"}
    )
    cashflow_section = _create_section(
        client,
        {
            "template_key": "real_estate_crowdfunding",
            "name": "Projects",
            "config": {"default_tax_rate": "21.00"},
        },
    )

    savings_account = client.post(
        f"/api/sections/{savings_section['id']}/accounts",
        {"name": "Main savings", "platform": "Synthetic Bank", "subtype": "Cash"},
        format="json",
    ).json()
    client.post(
        f"/api/sections/{savings_section['id']}/history",
        {"account_id": savings_account["id"], "date": "2026-02-15", "value": "1250.50"},
        format="json",
    )

    archived_account = client.post(
        f"/api/sections/{savings_section['id']}/accounts",
        {"name": "Archived savings", "platform": "Synthetic Bank", "subtype": "Cash"},
        format="json",
    ).json()
    client.post(
        f"/api/sections/{savings_section['id']}/history",
        {
            "account_id": archived_account["id"],
            "date": "2026-03-10",
            "value": "321.00",
            "contribution": "21.00",
            "earnings": "5.00",
        },
        format="json",
    )
    Account.objects.filter(pk=archived_account["id"]).update(archived_at=timezone.now())

    project = client.post(
        f"/api/sections/{cashflow_section['id']}/projects",
        {
            "name": "Valencia Loft",
            "platform": "Synthetic Crowd",
            "status": "active",
            "start_date": "2026-01-15",
            "maturity_date": "2027-01-15",
            "initial_capital": "5000",
            "new_capital": "4000",
            "expected_irr_percent": "8.5",
            "expected_term_months": 12,
            "movements": [
                {
                    "flow_type": "profit",
                    "effective_date": "2026-03-15",
                    "amount": "100",
                    "note": "Quarterly payout",
                }
            ],
        },
        format="json",
    ).json()
    archived_project = RealEstateInvestment.objects.create(
        workspace=Account.objects.get(pk=savings_account["id"]).workspace,
        section_id=cashflow_section["id"],
        provider_label="Synthetic Crowd",
        name="Archived Project",
        status=RealEstateInvestment.Status.COMPLETED,
        start_date=date(2025, 1, 1),
        currency="EUR",
        archived_at=timezone.now(),
    )

    archive_response = client.patch(
        f"/api/sections/{archived_section['id']}",
        {"archived": True},
        format="json",
    )
    assert archive_response.status_code == 200

    manual_asset = client.post(
        "/api/portfolio",
        {
            "name": "Reserve note",
            "asset_class": "Cash",
            "subtype": "Liquid",
            "platform": "Synthetic bank",
            "value": "1234.56789012",
        },
        format="json",
    ).json()
    archived_asset = ManualAsset.objects.create(
        workspace=Account.objects.get(pk=savings_account["id"]).workspace,
        name="Archived reserve",
        asset_class="Property",
        subtype="Private",
        provider_label="Synthetic platform",
        value=Decimal("765.43000001"),
        currency="EUR",
        valued_at=date(2026, 3, 31),
        archived_at=timezone.now(),
    )

    pref_response = client.patch(
        "/api/auth/preferences",
        {
            "overview_section_ids": [savings_section["id"]],
            "overview_include_manual_assets": True,
            "portfolio_section_ids": [cashflow_section["id"]],
            "portfolio_include_manual_assets": False,
        },
        format="json",
    )
    assert pref_response.status_code == 200

    client.put(
        "/api/budget",
        [{"categoria": "Housing", "cantidad": "850", "tipo": "Necesidad"}],
        format="json",
    )

    exported = client.get("/api/account/export")
    assert exported.status_code == 200
    assert "finanzr-export.json" in exported["Content-Disposition"]
    data = exported.json()

    assert data["format"] == "finanzr-workspace-v5"
    assert set(data) == {
        "format",
        "workspace",
        "summary",
        "sections",
        "preferences",
        "accounts",
        "account_snapshots",
        "instruments",
        "transactions",
        "market_prices",
        "stock_splits",
        "cashflow_projects",
        "manual_assets",
        "budget",
    }

    assert [s["id"] for s in data["sections"]] == [
        savings_section["id"],
        archived_section["id"],
        cashflow_section["id"],
    ]
    sections_by_id = {s["id"]: s for s in data["sections"]}
    assert sections_by_id[archived_section["id"]]["archived_at"] is not None
    assert sections_by_id[savings_section["id"]]["archived_at"] is None
    assert {
        "id",
        "name",
        "slug",
        "engine",
        "template_key",
        "patrimony_bucket",
        "icon",
        "color",
        "sort_order",
        "include_in_net_worth",
        "include_in_portfolio",
        "config",
        "archived_at",
    } <= set(sections_by_id[savings_section["id"]])

    assert data["preferences"] == {
        "overview": {
            "included_section_ids": [savings_section["id"]],
            "include_manual_assets": True,
            "scope": "personal",
        },
        "portfolio": {
            "included_section_ids": [cashflow_section["id"]],
            "include_manual_assets": False,
            "scope": "personal",
        },
    }

    accounts_by_id = {row["id"]: row for row in data["accounts"]}
    assert set(accounts_by_id) == {savings_account["id"], archived_account["id"]}
    assert accounts_by_id[savings_account["id"]]["section_id"] == savings_section["id"]
    assert accounts_by_id[savings_account["id"]]["tracking_mode"] == "balance"
    assert accounts_by_id[savings_account["id"]]["archived_at"] is None
    assert accounts_by_id[archived_account["id"]]["archived_at"] is not None
    assert all(
        set(row)
        == {
            "id",
            "section_id",
            "name",
            "tracking_mode",
            "subtype",
            "platform",
            "importer_slug",
            "currency",
            "archived_at",
            "workspace_id",
        }
        for row in data["accounts"]
    )

    snapshots_by_account = {row["account_id"]: row for row in data["account_snapshots"]}
    assert set(snapshots_by_account) == {savings_account["id"], archived_account["id"]}
    assert snapshots_by_account[savings_account["id"]]["value"] == "1250.50000000"
    assert snapshots_by_account[archived_account["id"]]["value"] == "321.00000000"
    assert all(
        set(row)
        == {
            "id",
            "account_id",
            "date",
            "value",
            "contribution",
            "earnings",
            "currency",
            "base_currency",
            "base_value",
            "base_contribution",
            "base_earnings",
            "fx_rate_to_base",
            "fx_rate_date",
            "fx_source",
        }
        for row in data["account_snapshots"]
    )

    projects_by_id = {row["id"]: row for row in data["cashflow_projects"]}
    assert set(projects_by_id) == {project["id"], str(archived_project.id)}
    active_export = projects_by_id[project["id"]]
    assert active_export["section_id"] == cashflow_section["id"]
    assert active_export["effective_default_tax_rate"] == 21.0
    assert active_export["archived_at"] is None
    assert [flow["flow_type"] for flow in active_export["cash_flows"]] == [
        "contribution",
        "reinvestment",
        "profit",
    ]
    assert projects_by_id[str(archived_project.id)]["archived_at"] is not None

    manual_by_id = {row["id"]: row for row in data["manual_assets"]}
    assert set(manual_by_id) == {manual_asset["id"], str(archived_asset.id)}
    assert manual_by_id[manual_asset["id"]]["value"] == pytest.approx(1234.56789012)
    assert manual_by_id[str(archived_asset.id)]["value"] == pytest.approx(765.43000001)
    assert manual_by_id[manual_asset["id"]]["archived_at"] is None
    assert manual_by_id[manual_asset["id"]]["valued_at"] == (
        ManualAsset.objects.get(pk=manual_asset["id"]).valued_at.isoformat()
    )
    assert archived_asset.archived_at is not None
    assert (
        manual_by_id[str(archived_asset.pk)]["archived_at"]
        == archived_asset.archived_at.isoformat()
    )
    assert manual_by_id[str(archived_asset.pk)]["valued_at"] == "2026-03-31"

    assert len(data["budget"]) == 1
    assert data["budget"][0]["categoria"] == "Housing"
    assert data["summary"] == client.get("/api/overview").json()["summary"]


@pytest.mark.django_db(transaction=True)
def test_workspace_export_v5_mixed_traded_section_all_four_kinds_exact_quantity_and_splits(
    api_session: tuple[APIClient, User],
) -> None:
    client, _user = api_session

    mixed = _create_section(client, {"template_key": "mixed_portfolio", "name": "All Markets"})
    account = client.post(
        f"/api/sections/{mixed['id']}/accounts",
        {"name": "Multi Broker", "platform": "Trade Republic", "importer_slug": ""},
        format="json",
    ).json()

    fund = client.post(
        f"/api/sections/{mixed['id']}/instruments",
        {
            "kind": "fund",
            "name": "Global Index Fund",
            "quote_currency": "EUR",
            "identifiers": [
                {"scheme": "isin", "value": "IE00SYNTHF01", "is_primary": True},
            ],
            "asset_class": "Equity",
            "subtype": "Global",
        },
        format="json",
    ).json()
    stock = client.post(
        f"/api/sections/{mixed['id']}/instruments",
        {
            "kind": "stock",
            "name": "Synthetic Tech",
            "quote_currency": "EUR",
            "identifiers": [
                {"scheme": "isin", "value": "US00SYNTHS01", "is_primary": True},
                {"scheme": "yahoo", "value": "SYNT", "is_primary": True},
            ],
        },
        format="json",
    ).json()
    etf = client.post(
        f"/api/sections/{mixed['id']}/instruments",
        {
            "kind": "etf",
            "name": "World Equity ETF",
            "quote_currency": "EUR",
            "identifiers": [
                {"scheme": "isin", "value": "IE00SYNTHE01", "is_primary": True},
                {"scheme": "yahoo", "value": "SYET.DE", "is_primary": True},
            ],
        },
        format="json",
    ).json()
    crypto = client.post(
        f"/api/sections/{mixed['id']}/instruments",
        {
            "kind": "crypto",
            "name": "Synthetic Coin",
            "quote_currency": "EUR",
            "identifiers": [
                {"scheme": "crypto_symbol", "value": "SYN", "is_primary": True},
                {"scheme": "yahoo", "value": "SYN-EUR", "is_primary": True},
            ],
        },
        format="json",
    ).json()

    exact_crypto_qty = "0.000000123456789012"
    for payload in (
        {
            "account_id": account["id"],
            "instrument_id": fund["id"],
            "trade_date": "2026-01-10",
            "settlement_date": "2026-01-12",
            "operation_type": "buy",
            "quantity": "10",
            "unit_price": "15",
            "net_amount": "150",
            "fee": "0",
            "currency": "EUR",
        },
        {
            "account_id": account["id"],
            "instrument_id": stock["id"],
            "trade_date": "2026-01-15",
            "operation_type": "buy",
            "quantity": "2",
            "unit_price": "50",
            "net_amount": "101",
            "fee": "1",
            "currency": "EUR",
            "is_saveback": True,
        },
        {
            "account_id": account["id"],
            "instrument_id": etf["id"],
            "trade_date": "2026-01-20",
            "operation_type": "buy",
            "quantity": "3",
            "unit_price": "100",
            "net_amount": "300",
            "fee": "0",
            "currency": "EUR",
        },
        {
            "account_id": account["id"],
            "instrument_id": crypto["id"],
            "trade_date": "2026-01-25",
            "operation_type": "buy",
            "quantity": exact_crypto_qty,
            "unit_price": "100000",
            "net_amount": "0.01",
            "fee": "0",
            "currency": "EUR",
        },
    ):
        created = client.post(f"/api/sections/{mixed['id']}/transactions", payload, format="json")
        assert created.status_code == 201, created.json()

    for instrument, close in (
        (fund, "16.5"),
        (stock, "55"),
        (etf, "110"),
        (crypto, "120000"),
    ):
        price_res = client.post(
            f"/api/sections/{mixed['id']}/prices",
            {"instrument_id": instrument["id"], "close": close, "currency": "EUR"},
            format="json",
        )
        assert price_res.status_code == 200, price_res.json()

    for instrument, ratio in ((stock, "2"), (etf, "3")):
        split_res = client.post(
            f"/api/sections/{mixed['id']}/splits",
            {
                "instrument_id": instrument["id"],
                "effective_date": "2026-02-01",
                "ratio": ratio,
                "source": "manual",
            },
            format="json",
        )
        assert split_res.status_code == 200, split_res.json()

    exported = client.get("/api/account/export")
    assert exported.status_code == 200
    data = exported.json()

    assert data["format"] == "finanzr-workspace-v5"
    instrument_kinds = {item["id"]: item["kind"] for item in data["instruments"]}
    assert instrument_kinds == {
        fund["id"]: "fund",
        stock["id"]: "stock",
        etf["id"]: "etf",
        crypto["id"]: "crypto",
    }
    assert all(
        set(item)
        == {
            "id",
            "kind",
            "name",
            "quote_currency",
            "identifiers",
            "asset_class",
            "subtype",
            "is_active",
            "market_error",
        }
        for item in data["instruments"]
    )

    tx_by_kind = {item["instrument_kind"]: item for item in data["transactions"]}
    assert set(tx_by_kind) == {"fund", "stock", "etf", "crypto"}
    assert all(item["section_id"] == mixed["id"] for item in data["transactions"])
    assert all(
        not {
            "external_id",
            "raw_metadata",
            "import_batch",
            "operacion_id",
            "fecha_operacion",
            "tipo_operacion",
        }
        & set(item)
        for item in data["transactions"]
    )
    assert tx_by_kind["crypto"]["quantity_exact"] == exact_crypto_qty
    assert tx_by_kind["stock"]["is_saveback"] is True

    prices_by_kind = {item["instrument_kind"]: item for item in data["market_prices"]}
    assert set(prices_by_kind) == {"fund", "stock", "etf", "crypto"}
    assert all(item["fx_error"] is None for item in data["market_prices"])
    assert prices_by_kind["etf"]["close"] == 110.0

    splits_by_instrument = {item["instrument_id"]: item for item in data["stock_splits"]}
    assert set(splits_by_instrument) == {stock["id"], etf["id"]}
    assert splits_by_instrument[stock["id"]]["ratio"] == 2.0
    assert splits_by_instrument[etf["id"]]["ratio"] == 3.0


def test_workspace_export_v5_handles_fx_errors_per_price_without_crashing(
    api_session: tuple[APIClient, User], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _user = api_session
    mixed = _create_section(client, {"template_key": "mixed_portfolio", "name": "FX Resilience"})
    account = client.post(
        f"/api/sections/{mixed['id']}/accounts",
        {"name": "USD Broker", "platform": "Synthetic Broker", "currency": "EUR"},
        format="json",
    ).json()
    etf = client.post(
        f"/api/sections/{mixed['id']}/instruments",
        {
            "kind": "etf",
            "name": "USD Index ETF",
            "quote_currency": "USD",
            "identifiers": [{"scheme": "isin", "value": "US00SYNTHFX1", "is_primary": True}],
        },
        format="json",
    ).json()
    fund = client.post(
        f"/api/sections/{mixed['id']}/instruments",
        {
            "kind": "fund",
            "name": "EUR Bond Fund",
            "quote_currency": "EUR",
            "identifiers": [{"scheme": "isin", "value": "IE00SYNTHFX1", "is_primary": True}],
        },
        format="json",
    ).json()
    client.post(
        f"/api/sections/{mixed['id']}/transactions",
        {
            "account_id": account["id"],
            "instrument_id": fund["id"],
            "trade_date": "2026-01-10",
            "operation_type": "buy",
            "quantity": "1",
            "unit_price": "10",
            "net_amount": "10",
            "fee": "0",
            "currency": "EUR",
        },
        format="json",
    )
    quoted_at = datetime(2026, 2, 1, 12, tzinfo=UTC)
    MarketPrice.objects.create(
        instrument_id=etf["id"],
        quoted_at=quoted_at,
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("200"),
        currency="USD",
        source="synthetic",
    )
    MarketPrice.objects.create(
        instrument_id=fund["id"],
        quoted_at=quoted_at,
        granularity=MarketPrice.Granularity.SPOT,
        close=Decimal("10"),
        currency="EUR",
        source="synthetic",
    )

    def fail_usd(quote: str, base: str, rate_date: date, **kwargs: Any) -> FxConversion:
        if quote == "USD":
            raise CurrencyConversionError("Synthetic USD conversion unavailable")
        return real_rate_to_base(quote, base, rate_date, **kwargs)

    monkeypatch.setattr(report_fx, "rate_to_base", fail_usd)

    response = client.get("/api/account/export")
    assert response.status_code == 200
    data = response.json()
    prices = {item["instrument_id"]: item for item in data["market_prices"]}

    assert prices[etf["id"]]["close"] == 200.0
    assert prices[etf["id"]]["currency"] == "USD"
    assert prices[etf["id"]]["base_close"] is None
    assert prices[etf["id"]]["fx_error"] == "Synthetic USD conversion unavailable"

    assert prices[fund["id"]]["close"] == 10.0
    assert prices[fund["id"]]["base_close"] == 10.0
    assert prices[fund["id"]]["fx_error"] is None
    assert len(data["transactions"]) == 1


@pytest.mark.django_db(transaction=True)
def test_workspace_export_v5_enforces_workspace_isolation_and_shared_target_sections(
    api_session: tuple[APIClient, User],
) -> None:
    owner_client, owner = api_session
    owner_workspace = owner.memberships.get().workspace

    owner_savings = _create_section(
        owner_client, {"template_key": "savings", "name": "Owner Savings"}
    )
    private_account = owner_client.post(
        f"/api/sections/{owner_savings['id']}/accounts",
        {"name": "Private vault", "platform": "Bank A"},
        format="json",
    ).json()
    shared_account = owner_client.post(
        f"/api/sections/{owner_savings['id']}/accounts",
        {"name": "Shared joint", "platform": "Bank B"},
        format="json",
    ).json()

    other_user = User.objects.create_user(email="other@example.com", password="synthetic-password")
    other_workspace = Workspace.objects.create(
        name="Other Workspace", slug="other-export-ws", base_currency="EUR"
    )
    WorkspaceMembership.objects.create(
        workspace=other_workspace, user=other_user, role=WorkspaceMembership.Role.OWNER
    )
    other_client = APIClient()
    other_client.force_authenticate(user=other_user)
    other_session = other_client.session
    other_session["active_workspace_id"] = str(other_workspace.pk)
    other_session.save()

    other_savings = _create_section(
        other_client, {"template_key": "savings", "name": "Target Savings"}
    )
    AssetShare.objects.create(
        target=other_workspace,
        target_section_id=other_savings["id"],
        account_id=shared_account["id"],
        access=AssetShare.Access.READ,
    )

    exported = other_client.get("/api/account/export")
    assert exported.status_code == 200
    data = exported.json()

    assert [s["id"] for s in data["sections"]] == [other_savings["id"]]
    assert [a["id"] for a in data["accounts"]] == [shared_account["id"]]
    assert data["accounts"][0]["section_id"] == other_savings["id"]
    assert data["accounts"][0]["workspace_id"] == str(owner_workspace.pk)
    assert private_account["id"] not in exported.content.decode()
    assert "Private vault" not in exported.content.decode()


@pytest.mark.django_db
def test_export_preserves_archived_shared_trades_with_conflicting_market_settings(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    membership = user.memberships.get()
    current = membership.workspace
    donor = Workspace.objects.create(name="Synthetic donor", slug="export-donor")
    section = _create_section(client, {"template_key": "stocks_etfs", "include_in_net_worth": True})
    day = date(2026, 1, 15)
    instrument = Instrument.objects.create(kind=Instrument.Kind.STOCK, name="Synthetic stock")
    native = Account.objects.create(
        workspace=current, section_id=section["id"], kind=Account.Kind.STOCKS, name="Native broker"
    )
    shared = Account.objects.create(
        workspace=donor,
        kind=Account.Kind.STOCKS,
        name="Archived broker",
        archived_at=timezone.now(),
    )
    AssetShare.objects.create(target=current, target_section_id=section["id"], account=shared)
    trades = [
        Transaction.objects.create(
            account=account,
            instrument=instrument,
            operation_type=Transaction.OperationType.BUY,
            trade_date=day,
            quantity=1,
            unit_price=10,
            net_amount=10,
            base_net_amount=10,
            currency="EUR",
            base_currency="EUR",
        )
        for account in (native, shared)
    ]
    prices = [
        WorkspaceMarketPriceOverride.objects.create(
            workspace=owner,
            instrument=instrument,
            close=close,
            currency="EUR",
            quoted_at=datetime(2026, 2, 1, 12, tzinfo=UTC),
        )
        for owner, close in ((current, 20), (donor, 30))
    ]
    WorkspaceFxOverride.objects.create(
        workspace=donor,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=day,
        rate=Decimal("0.8"),
    )
    split = StockSplit.objects.create(
        workspace=donor, instrument=instrument, effective_date=day, ratio=2
    )

    result = client.get("/api/account/export")
    assert result.status_code == 200, result.json()
    data = result.json()
    assert {row["id"] for row in data["transactions"]} == {str(trade.pk) for trade in trades}
    assert {row["id"] for row in data["accounts"] if row["archived_at"]} == {str(shared.pk)}
    assert data["instruments"][0]["market_error"] == "conflicting_market_settings"
    assert {row["id"] for row in data["market_prices"]} == {str(price.pk) for price in prices}
    assert {row["workspace_id"] for row in data["market_prices"]} == {
        str(current.pk),
        str(donor.pk),
    }
    for row in data["market_prices"]:
        assert row["market_error"] == "conflicting_market_settings"
        assert row["base_close"] is None
    assert data["stock_splits"][0]["id"] == str(split.pk)
    assert data["stock_splits"][0]["market_error"] == "conflicting_market_settings"

    Account.objects.filter(pk=shared.pk).update(archived_at=None)
    assert client.get("/api/overview").status_code == 400
    assert client.get(f"/api/sections/{section['id']}/analysis").status_code == 400


@pytest.mark.django_db
def test_export_excludes_splits_for_removed_catalog_instruments(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    current = user.memberships.get().workspace
    section = _create_section(client, {"template_key": "stocks_etfs"})
    instrument = Instrument.objects.create(
        kind=Instrument.Kind.STOCK, name="Synthetic unused stock"
    )
    WorkspaceInstrument.objects.create(workspace=current, instrument=instrument)
    split = StockSplit.objects.create(
        workspace=current, instrument=instrument, effective_date=date(2026, 1, 15), ratio=2
    )
    assert client.get("/api/account/export").json()["stock_splits"][0]["id"] == str(split.pk)

    deleted = client.delete(f"/api/sections/{section['id']}/instruments/{instrument.pk}")
    assert deleted.status_code == 200
    assert StockSplit.objects.filter(pk=split.pk).exists()
    response = client.get("/api/account/export")
    assert response.status_code == 200
    assert response.json()["instruments"] == []
    assert response.json()["stock_splits"] == []


@pytest.mark.django_db
def test_export_batches_foreign_snapshot_fx_for_export_and_overview(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    current = user.memberships.get().workspace
    section = _create_section(client, {"template_key": "savings"})
    account = Account.objects.create(
        workspace=current,
        section_id=section["id"],
        kind=Account.Kind.SAVINGS,
        name="Synthetic USD account",
        currency="USD",
    )
    start = date(2026, 1, 1)
    days = [start + timedelta(days=offset) for offset in range(10)]
    FxRate.objects.bulk_create(
        [
            FxRate(
                quote_currency="USD",
                base_currency="EUR",
                rate_date=day,
                rate=Decimal("0.7"),
                source="synthetic",
            )
            for day in days
        ]
    )
    WorkspaceFxOverride.objects.create(
        workspace=current,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=days[-1],
        rate=Decimal("0.9"),
    )

    def add_snapshots(dates: list[date]) -> None:
        AccountSnapshot.objects.bulk_create(
            [AccountSnapshot(account=account, date=day, currency="USD", value=100) for day in dates]
        )

    def export() -> tuple[dict[str, Any], list[str]]:
        with CaptureQueriesContext(connection) as queries:
            response = client.get("/api/account/export")
        assert response.status_code == 200
        fx_queries = [
            query["sql"]
            for query in queries
            if '"market_data_fxrate"' in query["sql"]
            or '"market_data_workspacefxoverride"' in query["sql"]
        ]
        return cast(dict[str, Any], response.json()), fx_queries

    add_snapshots(days[:1])
    first, first_fx_queries = export()
    add_snapshots(days[1:])
    last, last_fx_queries = export()

    assert len(first_fx_queries) == len(last_fx_queries) == 2
    assert [row["base_value"] for row in first["account_snapshots"]] == [70]
    assert [row["base_value"] for row in last["account_snapshots"]] == [70] * 9 + [90]
    assert first["summary"]["total_liquid"] == 70
    assert last["summary"]["total_liquid"] == 90
