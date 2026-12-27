"""Native mixed-asset section API integration and legacy parity."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Event
from typing import Any
from uuid import uuid4

import pytest
import yaml
from apps.accounts.models import Account
from apps.api import (
    analysis_queries,
    market_views,
    performance_queries,
    performance_views,
    section_traded_market_views,
)
from apps.imports.models import ImportBatch
from apps.market_data.fx import CurrencyConversionError, rates_to_base
from apps.market_data.models import StockSplit, WorkspaceFxOverride, WorkspaceMarketPriceOverride
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership, WorkspaceSection
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections
from django.db.models import QuerySet
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

KINDS = ["fund", "stock", "etf", "crypto"]
START = "2026-01-15"
END = "2026-01-31"
DATES = {"start": START, "end": END}


def make_section(
    workspace: Workspace, slug: str, kinds: list[str], **config: Any
) -> WorkspaceSection:
    return WorkspaceSection.objects.create(
        workspace=workspace,
        name="Synthetic portfolio",
        slug=slug,
        engine="traded_portfolio",
        patrimony_bucket="invested",
        config={"allowed_instrument_kinds": kinds, **config},
    )


def section_url(section: WorkspaceSection, suffix: str) -> str:
    return f"/api/sections/{section.pk}/{suffix}"


@pytest.fixture
def section(api_session: tuple[APIClient, User]) -> WorkspaceSection:
    _, user = api_session
    return make_section(
        user.memberships.get().workspace,
        "mixed-assets",
        KINDS,
        enable_transfers=True,
        enable_splits=True,
        enable_savebacks=True,
        enable_candlesticks=True,
    )


def create_account(client: APIClient, section: WorkspaceSection, **fields: Any) -> Any:
    response = client.post(
        section_url(section, "accounts"), {"name": "Synthetic account", **fields}, format="json"
    )
    assert response.status_code == 201, response.data
    return response.json()


def create_instrument(
    client: APIClient, section: WorkspaceSection, kind: str, **fields: Any
) -> Any:
    scheme = "crypto_symbol" if kind == "crypto" else "isin"
    response = client.post(
        section_url(section, "instruments"),
        {
            "kind": kind,
            "name": f"Synthetic {kind}",
            "identifiers": [
                {"scheme": scheme, "value": f"DEMO-{kind.upper()}", "is_primary": True},
                {"scheme": "yahoo", "value": f"DEMO-{kind.upper()}-EUR"},
            ],
            **fields,
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    return response.json()


def movement(account: dict[str, Any], instrument: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {
        "account_id": account["id"],
        "instrument_id": instrument["id"],
        "trade_date": START,
        "operation_type": "buy",
        "quantity": "2",
        "unit_price": "10",
        "net_amount": "20",
        **fields,
    }


def create_trade(client: APIClient, section: WorkspaceSection, payload: dict[str, Any]) -> Any:
    response = client.post(section_url(section, "transactions"), payload, format="json")
    assert response.status_code == 201, response.data
    return response.json()


@pytest.fixture
def charts(monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, float]]:
    history: dict[str, dict[str, float]] = {}

    def yahoo_chart(ticker: str, **_kwargs: Any) -> tuple[dict[str, str], list[dict[str, Any]]]:
        return {"currency": "EUR"}, [
            {
                "fecha": day,
                "precio": price,
                "open": price - 1,
                "high": price + 1,
                "low": price - 2,
                "close": price,
            }
            for day, price in history[ticker].items()
        ]

    monkeypatch.setattr(performance_views, "yahoo_chart", yahoo_chart)
    monkeypatch.setattr(market_views, "yahoo_chart", yahoo_chart)
    return history


@pytest.mark.parametrize(
    ("kind", "legacy_kind", "ticker", "close"),
    [
        ("fund", "funds", "SYNTH-FUND-EUR", 11.31),
        ("stock", "stocks", "SYNTH-STOCK-EUR", 55.35),
        ("crypto", "crypto", "BTC-EUR", 22.22),
    ],
)
def test_single_kind_parity_to_the_cent(
    traded_context: tuple[APIClient, User],
    charts: dict[str, dict[str, float]],
    kind: str,
    legacy_kind: str,
    ticker: str,
    close: float,
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    section = make_section(workspace, kind, [kind], enable_splits=True)
    account = Account.objects.get(workspace=workspace, kind=legacy_kind)
    account.section = section
    account.save(update_fields=("section",))
    buy = account.transactions.get()
    Transaction.objects.create(
        account=account,
        instrument=buy.instrument,
        trade_date=date(2026, 1, 23),
        operation_type="sell",
        quantity=Decimal("1"),
        unit_price=Decimal("80.13"),
        net_amount=Decimal("80.13"),
        base_net_amount=Decimal("80.13"),
    )
    charts[ticker] = {START: float(buy.unit_price or 0), END: close}
    for filter_params in ({}, {"account_id": str(account.pk)}):
        unified = client.get(section_url(section, "analysis"), filter_params)
        assert unified.status_code == 200
        selected = account if filter_params else None
        old = analysis_queries.asset_analysis(workspace, kind, selected)
        new = unified.json()
        if kind == "fund":
            assert isinstance(old, dict)
            old_positions = old["positions"]
            old_realized = old["realized_pnl"]
        else:
            assert isinstance(old, list)
            old_positions = old
            old_realized = sum(row["realized_pnl"] for row in old)
        for expected, actual in zip(old_positions, new["positions"], strict=True):
            for field in ("quantity", "cost", "current_price", "current_value", "unrealized_pnl"):
                assert actual[field] == expected[field]
            if kind != "fund":
                assert actual["realized_pnl"] == expected["realized_pnl"]
        assert new["realized_pnl"] == old_realized
        expected_performance = performance_queries.investment_performance_report(
            workspace,
            kind,
            selected,
            period=performance_queries.PerformancePeriod(
                "custom", date.fromisoformat(START), date.fromisoformat(END)
            ),
            dependencies=performance_views.performance_dependencies(),
        )
        actual_performance = client.get(section_url(section, "performance"), DATES | filter_params)
        assert actual_performance.status_code == 200
        assert expected_performance["data"]
        assert actual_performance.json() == expected_performance


def test_mixed_positions_and_performance_use_one_calendar(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    charts: dict[str, dict[str, float]],
) -> None:
    client, _ = api_session
    account = create_account(client, section, platform="Trade Republic", subtype="Synthetic mixed")
    for kind in KINDS:
        item = create_instrument(client, section, kind, provider="Synthetic provider")
        assert item["provider"] == "Synthetic provider"
        assert item["kind"] == kind and item["ticker"]
        fields = {"settlement_date": "2026-01-16"} if kind == "fund" else {}
        create_trade(client, section, movement(account, item, **fields))
        close = 14
        if kind == "etf":
            response = client.post(
                section_url(section, "splits"),
                {"instrument_id": item["id"], "effective_date": "2026-01-18", "ratio": 2},
                format="json",
            )
            assert response.status_code == 200, response.data
            create_trade(
                client,
                section,
                movement(
                    account,
                    item,
                    trade_date="2026-01-20",
                    quantity="1",
                    net_amount="5",
                    unit_price="5",
                    is_saveback=True,
                ),
            )
            close = 8
        else:
            sale_date = "2026-01-27" if kind == "fund" else "2026-01-29"
            create_trade(
                client,
                section,
                movement(
                    account,
                    item,
                    trade_date=sale_date,
                    quantity="1",
                    unit_price="13",
                    net_amount="13",
                    operation_type="sell",
                ),
            )
        assert (
            client.post(
                section_url(section, "prices"),
                {"instrument_id": item["id"], "close": close},
                format="json",
            ).status_code
            == 200
        )
        charts[item["ticker"]] = {START: close if kind != "etf" else 10, END: close}

    response = client.get(section_url(section, "transactions"), {"instrument_kind": "etf"})
    assert [row["is_saveback"] for row in response.json()] == [False, True]
    analysis = client.get(section_url(section, "analysis"), {"ignore_savebacks": "1"}).json()
    assert analysis["allowed_instrument_kinds"] == KINDS
    assert analysis["realized_pnl_by_kind"] == {"fund": 3, "stock": 3, "etf": 0, "crypto": 3}
    assert analysis["realized_pnl"] == 9
    positions = {row["instrument_kind"]: row for row in analysis["positions"]}
    assert set(positions) == set(KINDS)
    etf = positions["etf"]
    assert (etf["quantity"], etf["cost"], etf["average_price"], etf["current_value"]) == (
        5,
        20,
        4,
        40,
    )
    assert etf["identifier"] == "DEMO-ETF" and etf["quote_currency"] == "EUR"
    assert etf["unrealized_pnl"] == 20

    report = client.get(
        section_url(section, "performance"), DATES | {"ignore_savebacks": "1"}
    ).json()
    assert report["base_currency"] == "EUR"
    points = {row["date"]: row for row in report["data"]}
    assert points["2026-01-20"] == {
        "date": "2026-01-20",
        "value": 109,
        "invested": 80,
        "pnl": 29,
        "pnl_percent": 36.25,
    }
    assert points["2026-01-27"]["value"] == 95
    assert points[END] == {
        "date": END,
        "value": 82,
        "invested": 41,
        "pnl": 41,
        "pnl_percent": 51.25,
    }
    all_period = client.get(
        section_url(section, "performance"), {"range": "all", "ignore_savebacks": "1"}
    )
    assert all_period.status_code == 200 and all_period.json()["range"] == "all"
    assert all_period.json()["data"] == report["data"]

    # By default (exclude_savebacks=False), saveback cost is included (20 + 5).
    default_positions = {
        row["instrument_kind"]: row
        for row in client.get(section_url(section, "analysis")).json()["positions"]
    }
    assert default_positions["etf"]["cost"] == 25

    # Persisting exclude_savebacks=True in section config applies automatically
    # to both analysis and performance without passing ?ignore_savebacks=1.
    updated_section = client.patch(
        f"/api/sections/{section.pk}",
        {"config": {**section.config, "exclude_savebacks": True}},
        format="json",
    )
    assert updated_section.status_code == 200
    assert updated_section.json()["config"]["exclude_savebacks"] is True

    persisted_analysis = {
        row["instrument_kind"]: row
        for row in client.get(section_url(section, "analysis")).json()["positions"]
    }
    assert persisted_analysis["etf"]["cost"] == 20
    persisted_perf = client.get(section_url(section, "performance"), DATES).json()
    assert persisted_perf["data"] == report["data"]

    # An explicit query parameter still overrides the stored default when supplied.
    override_positions = {
        row["instrument_kind"]: row
        for row in client.get(section_url(section, "analysis"), {"ignore_savebacks": "0"}).json()[
            "positions"
        ]
    }
    assert override_positions["etf"]["cost"] == 25


def test_catalog_market_and_precise_fx_transaction_crud(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    charts: dict[str, dict[str, float]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_session
    account = create_account(client, section)
    etf = create_instrument(client, section, "etf")
    crypto = create_instrument(client, section, "crypto")
    fund = create_instrument(client, section, "fund")
    stock = create_instrument(client, section, "stock")
    # SQLite's numeric affinity can round this column to 15 significant digits.
    quantity = (
        "0.123456789012345678" if connection.vendor == "postgresql" else "0.123456789012345000"
    )
    trade = create_trade(
        client,
        section,
        movement(
            account,
            crypto,
            quantity=quantity,
            currency="USD",
            fx_rate_to_base="0.8",
        ),
    )
    detail = section_url(section, f"transactions/{trade['id']}")
    assert trade["quantity"] == quantity and trade["base_net_amount"] == 16
    updated = client.patch(detail, {"market": "Synthetic"}, format="json")
    assert updated.status_code == 200, updated.data
    assert updated.json()["quantity"] == quantity and updated.json()["base_net_amount"] == 16
    updated = client.patch(detail, {"net_amount": "30"}, format="json")
    assert updated.status_code == 200, updated.data
    assert updated.json()["base_net_amount"] == 24
    assert Transaction.objects.get(pk=trade["id"]).quantity == Decimal(quantity)
    transfer = create_trade(
        client,
        section,
        movement(
            account,
            fund,
            operation_type="transfer_in",
            settlement_date="2026-01-16",
        ),
    )
    assert transfer["cash_flow_type"] == "internal" and transfer["settlement_date"] == "2026-01-16"
    transfers = section_url(section, f"transactions/{transfer['id']}")
    assert client.delete(transfers).status_code == 200
    assert client.delete(detail).status_code == 200

    updated_asset = client.patch(
        section_url(section, f"instruments/{etf['id']}"),
        {"name": "Synthetic renamed ETF", "quote_currency": "EUR", "provider": "Synthetic issuer"},
        format="json",
    )
    assert updated_asset.status_code == 200, updated_asset.data
    assert updated_asset.json()["ticker"] == etf["ticker"]
    assert updated_asset.json()["provider"] == "Synthetic issuer"

    monkeypatch.setattr(market_views, "quote_price", lambda _ticker: (17, "EUR"))
    assert {
        row["instrument_id"]
        for row in client.post(section_url(section, "prices/fetch")).json()["results"]
        if row["base_close"] == 17
    } == {etf["id"], crypto["id"], fund["id"], stock["id"]}
    for kind_item in (etf, crypto, fund, stock):
        charts[kind_item["ticker"]] = {START: 10, END: 17}
        chart = client.get(section_url(section, f"chart/{kind_item['id']}"), DATES)
        assert chart.status_code == 200, chart.data
        assert chart.json()["data"][-1]["close"] == 17
        assert ("open" in chart.json()["data"][-1]) is (kind_item["kind"] != "fund")
    section.config["enable_candlesticks"] = False
    section.save(update_fields=("config",))
    line = client.get(section_url(section, f"chart/{etf['id']}"), DATES).json()["data"]
    assert line[-1] == {"date": END, "close": 17}

    prices = section_url(section, "prices")
    assert (
        client.post(prices, {"instrument_id": etf["id"], "close": "23"}, format="json").status_code
        == 200
    )
    assert {row["instrument_id"]: row["close"] for row in client.get(prices).json()}[
        etf["id"]
    ] == 23
    assert client.delete(f"{prices}/{etf['id']}").status_code == 200
    assert {row["instrument_id"]: row["close"] for row in client.get(prices).json()}[
        etf["id"]
    ] == 17

    for kind_item in (stock, etf):
        splits = section_url(section, "splits")
        split = client.post(
            splits,
            {"instrument_id": kind_item["id"], "effective_date": END, "ratio": 2},
            format="json",
        )
        assert split.status_code == 200, split.data
        assert client.get(splits).json() == [split.json()]
        assert client.delete(f"{splits}/{split.json()['id']}").status_code == 200
    assert client.delete(section_url(section, f"instruments/{etf['id']}")).status_code == 200
    assert etf["id"] not in {
        row["id"] for row in client.get(section_url(section, "instruments")).json()
    }
    assert client.get(section_url(section, f"chart/{etf['id']}")).status_code == 404
    assert client.delete(section_url(section, f"accounts/{account['id']}")).status_code == 200


def upload_file() -> SimpleUploadedFile:
    return SimpleUploadedFile(
        "synthetic.csv",
        b"txid,pair,time,type,price,cost,fee,vol\n"
        b"synthetic-tx,BTC/EUR,2026-01-20 12:00:00,buy,100000,100,1,0.001\n",
        content_type="text/csv",
    )


def test_importer_catalog_and_import_compatibility(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    crypto = make_section(section.workspace, "crypto", ["crypto"])
    etf = make_section(section.workspace, "etf", ["etf"])
    catalogs = {
        item.slug: {row["slug"] for row in client.get(section_url(item, "importers")).json()}
        for item in (section, crypto, etf)
    }
    assert catalogs == {
        section.slug: {"fund_broker", "trade_republic", "kraken_spot"},
        "crypto": {"kraken_spot"},
        "etf": set(),
    }
    assert (
        client.post(
            section_url(crypto, "accounts"),
            {"name": "Synthetic", "importer_slug": "trade_republic"},
            format="json",
        ).status_code
        == 400
    )
    account = create_account(client, section, importer_slug="kraken_spot")
    import_url = section_url(section, f"imports/{account['id']}")
    response = client.post(import_url, {"file": upload_file()})
    assert response.status_code == 200, response.data
    assert response.json()["imported"] == 1
    assert client.post(import_url, {"file": upload_file()}).json()["duplicate"] is True
    assert Transaction.objects.get().instrument.kind == "crypto"
    assert ImportBatch.objects.count() == 1

    # Simulate previously stored invalid importer configuration and verify the
    # native endpoint refuses to use it, even with a valid file.
    incompatible = create_account(client, crypto)
    Account.objects.filter(pk=incompatible["id"]).update(importer_slug="trade_republic")
    rejected = client.post(
        section_url(crypto, f"imports/{incompatible['id']}"), {"file": upload_file()}
    )
    assert rejected.status_code == 400
    assert ImportBatch.objects.count() == 1


@pytest.mark.parametrize("role", ["owner", "editor", "viewer"])
def test_account_and_transaction_roles(
    api_session: tuple[APIClient, User], section: WorkspaceSection, role: str
) -> None:
    client, user = api_session
    account = create_account(client, section)
    item = create_instrument(client, section, "stock")
    trade = create_trade(client, section, movement(account, item))
    member = user.memberships.get()
    member.role = role
    member.save(update_fields=("role",))
    can_write = role != "viewer"
    path = section_url(section, "accounts")
    row = client.get(path).json()[0]
    assert row["can_edit"] is row["can_delete"] is can_write
    assert client.post(path, {"name": "Synthetic second"}, format="json").status_code == (
        201 if can_write else 403
    )
    assert client.patch(
        f"{path}/{account['id']}", {"name": "Updated"}, format="json"
    ).status_code == (200 if can_write else 403)
    trade_url = section_url(section, f"transactions/{trade['id']}")
    assert client.patch(trade_url, {"market": "Synthetic"}, format="json").status_code == (
        200 if can_write else 403
    )
    assert client.delete(trade_url).status_code == (200 if can_write else 403)


def test_shared_visibility_permissions_and_archived_owner(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(name="Synthetic donor", slug="donor")
    owned = make_section(donor, "owner-crypto", ["crypto"])
    item = Account.objects.create(
        workspace=donor,
        section=owned,
        name="Synthetic shared",
        kind=Account.Kind.CRYPTO,
        importer_slug="kraken_spot",
    )
    share = AssetShare.objects.create(
        target=section.workspace, target_section=section, account=item
    )
    crypto = create_instrument(client, section, "crypto")
    account_path = section_url(section, f"accounts/{item.pk}")
    import_path = section_url(section, f"imports/{item.pk}")
    trade_path = section_url(section, "transactions")
    data = movement({"id": str(item.pk)}, crypto)
    row = client.get(section_url(section, "accounts")).json()[0]
    assert row["is_shared"] is True and row["can_edit"] is row["can_delete"] is False
    assert client.get(section_url(owned, "accounts")).status_code == 404
    assert client.patch(account_path, {"name": "Updated"}, format="json").status_code == 403
    assert client.post(trade_path, data, format="json").status_code == 403
    assert client.post(import_path, {"file": upload_file()}).status_code == 403

    share.access = AssetShare.Access.EDIT
    share.save(update_fields=("access",))
    assert client.patch(account_path, {"name": "Updated"}, format="json").status_code == 200
    assert (
        client.patch(account_path, {"importer_slug": "trade_republic"}, format="json").status_code
        == 400
    )
    trade = create_trade(client, section, data)
    assert client.delete(account_path).status_code == 403
    assert (
        client.post(
            section_url(section, "prices"),
            {"instrument_id": crypto["id"], "close": 20},
            format="json",
        ).status_code
        == 403
    )

    owned.archived_at = timezone.now()
    owned.save(update_fields=("archived_at",))
    assert client.get(trade_path).json()[0]["id"] == trade["id"]
    assert client.get(section_url(section, "accounts")).json()[0]["can_edit"] is False
    assert client.patch(account_path, {"name": "Archived"}, format="json").status_code == 409
    assert client.post(trade_path, data, format="json").status_code == 409
    assert client.delete(f"{trade_path}/{trade['id']}").status_code == 409
    assert client.post(import_path, {"file": upload_file()}).status_code == 409

    other = make_section(section.workspace, "other-section", ["crypto"])
    assert (
        client.get(section_url(other, "transactions"), {"account_id": str(item.pk)}).status_code
        == 404
    )
    assert client.delete(section_url(other, f"transactions/{trade['id']}")).status_code == 404


def test_importer_change_revalidates_incoming_placements(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account = create_account(client, section, importer_slug="kraken_spot")
    recipient = Workspace.objects.create(name="Synthetic recipient", slug="recipient")
    target = make_section(recipient, "recipient-crypto", ["crypto"])
    AssetShare.objects.create(target=recipient, target_section=target, account_id=account["id"])

    response = client.patch(
        section_url(section, f"accounts/{account['id']}"),
        {"importer_slug": "fund_broker", "name": "Synthetic change"},
        format="json",
    )
    assert response.status_code == 400
    item = Account.objects.get(pk=account["id"])
    assert item.importer_slug == "kraken_spot" and item.name == account["name"]


def test_shared_transaction_locks_workspaces_before_account(
    api_session: tuple[APIClient, User], section: WorkspaceSection, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api_session
    donor = Workspace.objects.create(name="Synthetic donor", slug="transaction-donor")
    source = make_section(donor, "owner-stock", ["stock"])
    account = Account.objects.create(
        workspace=donor, section=source, name="Synthetic shared", kind=Account.Kind.STOCKS
    )
    AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        account=account,
        access=AssetShare.Access.EDIT,
    )
    asset = create_instrument(client, section, "stock")
    lock_calls: list[tuple[type[Any], tuple[str, ...]]] = []
    sql_locks: list[tuple[str, tuple[Any, ...]]] = []
    select_for_update = QuerySet.select_for_update

    def trace_lock(queryset: QuerySet[Any], **kwargs: Any) -> QuerySet[Any]:
        lock_calls.append((queryset.model, kwargs.get("of", ())))
        return select_for_update(queryset, **kwargs)

    def trace_query(
        execute: Callable[..., Any], sql: str, params: tuple[Any, ...], many: bool, context: Any
    ) -> Any:
        if " FOR " in sql:
            sql_locks.append((sql, params))
        return execute(sql, params, many, context)

    monkeypatch.setattr(QuerySet, "select_for_update", trace_lock)
    with connection.execute_wrapper(trace_query):
        create_trade(client, section, movement({"id": str(account.pk)}, asset))
    assert lock_calls[:2] == [(Workspace, ()), (Account, ("self",))]
    if connection.vendor == "postgresql":
        workspace_sql, workspace_ids = sql_locks[0]
        account_sql, _ = sql_locks[1]
        assert "ORDER BY 1 ASC FOR NO KEY UPDATE" in workspace_sql
        assert set(map(str, workspace_ids)) == {str(donor.pk), str(section.workspace_id)}
        assert account_sql.endswith(f'FOR UPDATE OF "{Account._meta.db_table}"')


def test_wrong_engine_disabled_features_and_archived_target(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    stock_section = make_section(section.workspace, "stock-only", ["stock"], enable_splits=False)
    account = create_account(client, stock_section)
    stock = create_instrument(client, section, "stock")
    crypto = create_instrument(client, section, "crypto")
    stock_trade = movement(account, stock)
    assert (
        client.post(
            section_url(stock_section, "transactions"), movement(account, crypto), format="json"
        ).status_code
        == 400
    )
    assert (
        client.post(
            section_url(stock_section, "transactions"),
            stock_trade | {"is_saveback": True},
            format="json",
        ).status_code
        == 400
    )
    assert client.get(section_url(stock_section, "splits")).status_code == 200
    assert (
        client.post(
            section_url(stock_section, "splits"),
            {"instrument_id": stock["id"], "effective_date": END, "ratio": 2},
            format="json",
        ).status_code
        == 400
    )
    crypto_only = make_section(section.workspace, "crypto-only", ["crypto"], enable_splits=True)
    assert client.get(section_url(crypto_only, "splits")).status_code == 400
    balance = WorkspaceSection.objects.create(
        workspace=section.workspace,
        name="Synthetic balance",
        slug="balance",
        engine="balance_accounts",
        patrimony_bucket="liquid",
    )
    for suffix in (
        "instruments",
        "transactions",
        "prices",
        "splits",
        "analysis",
        "performance",
        "importers",
    ):
        assert client.get(section_url(balance, suffix)).status_code == 400
        assert client.get(f"/api/sections/{uuid4()}/{suffix}").status_code == 404
    assert (
        client.get(section_url(stock_section, "performance"), {"start": START}).status_code == 400
    )
    assert (
        client.get(section_url(stock_section, "analysis"), {"account_id": "invalid"}).status_code
        == 400
    )

    trade = create_trade(client, stock_section, stock_trade)
    stock_section.archived_at = timezone.now()
    stock_section.save(update_fields=("archived_at",))
    assert client.get(section_url(stock_section, "analysis")).status_code == 200
    for suffix, data in (
        ("transactions", stock_trade),
        ("accounts", {"name": "Synthetic"}),
        ("prices", {"instrument_id": stock["id"], "close": 10}),
        ("prices/fetch", {}),
    ):
        assert (
            client.post(section_url(stock_section, suffix), data, format="json").status_code == 409
        )
    assert (
        client.delete(section_url(stock_section, f"transactions/{trade['id']}")).status_code == 409
    )


def test_market_scopes_ignore_excluded_and_archived_accounts(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    charts: dict[str, dict[str, float]],
) -> None:
    client, _ = api_session
    stock = create_instrument(client, section, "stock")
    account = create_account(client, section)
    trade = create_trade(client, section, movement(account, stock))
    other_section = make_section(section.workspace, "other-target", ["stock"])
    for name, placement, archived in (
        ("elsewhere", other_section, False),
        ("archived", section, True),
    ):
        donor = Workspace.objects.create(name=name, slug=name)
        owning_section = make_section(donor, f"{name}-source", ["stock"])
        donor_account = Account.objects.create(
            workspace=donor, section=owning_section, name=name, kind=Account.Kind.STOCKS
        )
        Transaction.objects.create(
            account=donor_account,
            instrument_id=stock["id"],
            trade_date=START,
            operation_type="buy",
            quantity=2,
            net_amount=20,
        )
        AssetShare.objects.create(
            target=section.workspace, target_section=placement, account=donor_account
        )
        WorkspaceMarketPriceOverride.objects.create(
            workspace=donor,
            instrument_id=stock["id"],
            quoted_at=timezone.now(),
            close=999,
            currency="EUR",
        )
        if archived:
            donor_account.archived_at = timezone.now()
            donor_account.save(update_fields=("archived_at",))
    charts[stock["ticker"]] = {START: 10, END: 17}
    assert client.get(section_url(section, "transactions")).json()[0]["id"] == trade["id"]
    assert client.get(section_url(section, "analysis")).status_code == 200
    assert client.get(section_url(section, "prices")).status_code == 200
    assert client.get(section_url(section, "chart/" + stock["id"]), DATES).status_code == 200
    assert client.get(section_url(section, "performance"), DATES).json()["data"][-1]["value"] == 34


def test_traded_openapi_contract(api_session: tuple[APIClient, User]) -> None:
    client, _ = api_session
    document = yaml.safe_load(client.get("/api/schema/").content)
    base = "/api/sections/{section_id}"
    paths = document["paths"]
    components = document["components"]["schemas"]
    for route, methods in {
        "instruments": {"get", "post"},
        "instruments/{instrument_id}": {"patch", "delete"},
        "transactions": {"get", "post"},
        "transactions/{transaction_id}": {"patch", "delete"},
        "prices": {"get", "post"},
        "prices/{instrument_id}": {"delete"},
        "prices/fetch": {"post"},
        "splits": {"get", "post"},
        "splits/{split_id}": {"delete"},
        "analysis": {"get"},
        "performance": {"get"},
        "chart/{instrument_id}": {"get"},
        "importers": {"get"},
        "imports/{account_id}": {"post"},
    }.items():
        assert set(paths[f"{base}/{route}"]) == methods
    assert (
        "multipart/form-data"
        in paths[f"{base}/imports/{{account_id}}"]["post"]["requestBody"]["content"]
    )
    assert "instrument_kind" in components["SectionPosition"]["properties"]
    position = components["SectionPosition"]["properties"]
    assert position["quantity"]["type"] == "number"
    assert position["quantity_exact"]["type"] == "string"
    assert set(components["SectionTransactionCreate"]["required"]) == {
        "account_id",
        "instrument_id",
        "net_amount",
        "operation_type",
        "quantity",
        "trade_date",
        "unit_price",
    }
    assert components["SectionTransactionResponse"]["properties"]["quantity"]["type"] == "string"
    assert set(
        parameter["name"] for parameter in paths[f"{base}/performance"]["get"]["parameters"]
    ) == {"account_id", "start", "end", "range", "ignore_savebacks", "section_id"}

    for path, method in (("accounts", "post"), ("accounts/{account_id}", "patch")):
        body = paths[f"{base}/{path}"][method]["requestBody"]["content"]["application/json"]
        refs = body["schema"]["anyOf"]
        balance, traded = [components[ref["$ref"].rsplit("/", 1)[-1]] for ref in refs]
        assert balance["additionalProperties"] is traded["additionalProperties"] is False
        assert "importer_slug" not in balance["properties"]
        assert "importer_slug" in traded["properties"]
    traded_account_props = components["TradedAccountResponse"]["properties"]
    for capability in (
        "allowed_instrument_kinds",
        "enable_transfers",
        "enable_savebacks",
        "allowed_importer_slugs",
    ):
        assert capability in traded_account_props


def shared_account(
    section: WorkspaceSection, kind: Account.Kind, **fields: Any
) -> tuple[WorkspaceSection, Account, AssetShare]:
    donor = Workspace.objects.create(name="Synthetic donor", slug="donor")
    owner_section = make_section(
        donor,
        "owner-portfolio",
        section.config["allowed_instrument_kinds"],
        enable_transfers=True,
        enable_savebacks=True,
    )
    account = Account.objects.create(
        workspace=donor, section=owner_section, kind=kind, name="Synthetic shared", **fields
    )
    share = AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        account=account,
        access=AssetShare.Access.EDIT,
    )
    return owner_section, account, share


def test_shared_fx_snapshot_does_not_change_owner_overrides(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    source, account, _ = shared_account(section, Account.Kind.STOCKS)
    stock = create_instrument(client, section, "stock")
    data = movement({"id": str(account.pk)}, stock, currency="USD", fx_rate_to_base="0.8")
    trade = create_trade(client, section, data)
    assert trade["base_net_amount"] == 16
    assert not WorkspaceFxOverride.objects.exists()

    override = WorkspaceFxOverride.objects.create(
        workspace=source.workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=date.fromisoformat(START),
        rate=Decimal("0.9"),
    )
    assert create_trade(client, section, data)["fx_rate_to_base"] == 0.8
    detail = section_url(section, f"transactions/{trade['id']}")
    updated = client.patch(detail, {"net_amount": "30"}, format="json")
    assert updated.status_code == 200 and updated.json()["base_net_amount"] == 24
    assert WorkspaceFxOverride.objects.get(pk=override.pk).rate == Decimal("0.9")
    override.delete()
    assert client.patch(detail, {"net_amount": "40"}, format="json").json()["base_net_amount"] == 32
    assert not WorkspaceFxOverride.objects.exists()

    native = create_account(client, section)
    trade = create_trade(client, section, data | {"account_id": native["id"]})
    override = WorkspaceFxOverride.objects.get(workspace=section.workspace)
    assert override.rate == Decimal("0.8")
    override.delete()
    detail = section_url(section, f"transactions/{trade['id']}")
    assert client.patch(detail, {"net_amount": "30"}, format="json").json()["base_net_amount"] == 24
    assert not WorkspaceFxOverride.objects.exists()


def test_split_delete_rechecks_authorized_workspace_after_share_revocation(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = api_session
    source, account, share = shared_account(section, Account.Kind.STOCKS)
    WorkspaceMembership.objects.create(user=user, workspace=source.workspace, role="owner")
    stock = create_instrument(client, section, "stock")
    create_trade(client, section, movement({"id": str(account.pk)}, stock))
    foreign_split = StockSplit.objects.create(
        workspace=source.workspace,
        instrument_id=stock["id"],
        effective_date=date.fromisoformat(END),
        ratio=Decimal(2),
    )
    share_path = f"/api/workspaces/shares/{share.pk}"
    splits_path = section_url(section, "splits")
    assert client.get(splits_path).json()[0]["id"] == str(foreign_split.pk)

    locks: list[tuple[str, tuple[Any, ...]]] = []

    def trace_query(
        execute: Callable[..., Any], sql: str, params: tuple[Any, ...], many: bool, context: Any
    ) -> Any:
        if " FOR " in sql:
            locks.append((sql, params))
        return execute(sql, params, many, context)

    with connection.execute_wrapper(trace_query):
        assert client.patch(share_path, {"access": "edit"}, format="json").status_code == 200
    if connection.vendor == "postgresql":
        assert "ORDER BY 1 ASC FOR NO KEY UPDATE" in locks[0][0]
        assert set(locks[0][1]) == {source.workspace_id, section.workspace_id}
    locks.clear()
    market_scope = section_traded_market_views._market_scope

    def revoke_before_scope(context: Any, instrument_id: Any, *, write: bool = False) -> Workspace:
        assert write
        with connection.execute_wrapper(trace_query):
            assert client.delete(share_path).status_code == 204
        return market_scope(context, instrument_id, write=write)

    monkeypatch.setattr(section_traded_market_views, "_market_scope", revoke_before_scope)
    result = client.delete(f"{splits_path}/{foreign_split.pk}")
    assert result.status_code == 404
    assert StockSplit.objects.filter(pk=foreign_split.pk, workspace=source.workspace).exists()
    if connection.vendor == "postgresql":
        assert "ORDER BY 1 ASC FOR NO KEY UPDATE" in locks[0][0]
        assert set(locks[0][1]) == {source.workspace_id, section.workspace_id}


def test_metadata_patch_preserves_saveback_after_provider_rename(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account = create_account(client, section, platform="Trade Republic")
    etf = create_instrument(client, section, "etf")
    trade = create_trade(client, section, movement(account, etf, is_saveback=True))
    renamed = client.patch(
        section_url(section, f"accounts/{account['id']}"),
        {"platform": "Synthetic renamed broker"},
        format="json",
    )
    assert renamed.status_code == 200
    with CaptureQueriesContext(connection) as queries:
        updated = client.patch(
            section_url(section, f"transactions/{trade['id']}"),
            {"market": "Synthetic"},
            format="json",
        )
    assert updated.status_code == 200 and updated.json()["is_saveback"] is True
    assert Transaction.objects.get(pk=trade["id"]).is_saveback
    updates = [
        query["sql"]
        for query in queries
        if query["sql"].startswith(f'UPDATE "{Transaction._meta.db_table}"')
    ]
    assert len(updates) == 1
    assert updates[0].split(" SET ")[1].split(" WHERE ")[0] == "\"market\" = 'Synthetic'"


def test_crypto_position_preserves_exact_quantity(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    account = create_account(client, section)
    crypto = create_instrument(client, section, "crypto")
    quantity = (
        "0.123456789012345678" if connection.vendor == "postgresql" else "0.123456789012345000"
    )
    create_trade(client, section, movement(account, crypto, quantity=quantity))
    create_trade(client, section, movement(account, crypto, quantity="0.000000000000000001"))
    result = client.get(section_url(section, "analysis"))
    assert result.status_code == 200, result.data
    position = result.json()["positions"][0]
    exact = Decimal(quantity) + Decimal("0.000000000000000001")
    assert position["quantity_exact"] == format(exact, "f")
    assert isinstance(position["quantity"], float) and position["quantity"] == float(exact)


@pytest.mark.parametrize("disabled_placement", ["native", "owner", "target"])
@pytest.mark.parametrize(
    ("kind", "slug", "flag", "csv"),
    [
        (
            Account.Kind.FUNDS,
            "fund_broker",
            "enable_transfers",
            b"2026-01-15;2026-01-17;synthetic-transfer;Synthetic;SUSCR.POR TRASPASO I;"
            b"DEMO-FUND;Synthetic Fund;2;EUR;10;20\n",
        ),
        (
            Account.Kind.STOCKS,
            "trade_republic",
            "enable_savebacks",
            b"transaction_id,date,type,category,asset_class,symbol,name,shares,amount,fee,price,"
            b"description,tax\n"
            b"synthetic-benefit,2026-01-15,BENEFITS_SAVEBACK,,,,,,20,,,Synthetic,0\n"
            b"synthetic-buy,2026-01-15,TRADE,TRADING,STOCK,DEMO-STOCK,Synthetic Stock,2,-20,0,10,"
            b"Savings plan execution,0\n",
        ),
    ],
)
def test_upload_requires_feature_enabled_in_both_placements(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    disabled_placement: str,
    kind: Account.Kind,
    slug: str,
    flag: str,
    csv: bytes,
) -> None:
    client, _ = api_session
    if disabled_placement == "native":
        disabled = section
        account = Account.objects.get(pk=create_account(client, section, importer_slug=slug)["id"])
    else:
        source, account, _ = shared_account(section, kind, importer_slug=slug)
        disabled = source if disabled_placement == "owner" else section
    disabled.config[flag] = False
    disabled.save(update_fields=["config"])

    def send_upload() -> Any:
        fields: dict[str, Any] = {"file": SimpleUploadedFile("synthetic.csv", csv)}
        return client.post(section_url(section, f"imports/{account.pk}"), fields)

    rejected = send_upload()
    assert rejected.status_code == 400, rejected.data
    assert not Transaction.objects.exists() and not ImportBatch.objects.exists()
    disabled.config[flag] = True
    disabled.save(update_fields=["config"])
    accepted = send_upload()
    assert accepted.status_code == 200 and accepted.json()["imported"] == 1, accepted.data
    transaction = Transaction.objects.get(account=account)
    if flag == "enable_transfers":
        assert transaction.operation_type == Transaction.OperationType.TRANSFER_IN
    else:
        assert transaction.is_saveback


@pytest.mark.django_db(transaction=True)
def test_upload_and_section_narrowing_lock_workspace_before_account(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row locking")
    _, user = api_session
    source, account, _ = shared_account(section, Account.Kind.CRYPTO, importer_slug="kraken_spot")
    workspace_locked = Event()
    upload_entered_lock = Event()
    release_narrowing = Event()
    upload_locks: list[tuple[str, tuple[Any, ...]]] = []
    narrowing_locks: list[str] = []
    workspace_table = f'"{Workspace._meta.db_table}"'
    account_table = f'"{Account._meta.db_table}"'

    def narrow() -> int:
        def trace(
            execute: Callable[..., Any], sql: str, params: tuple[Any, ...], many: bool, context: Any
        ) -> Any:
            result = execute(sql, params, many, context)
            if " FOR " in sql:
                narrowing_locks.append(sql)
                if workspace_table in sql and not workspace_locked.is_set():
                    workspace_locked.set()
                    assert release_narrowing.wait(10)
            return result

        client = APIClient()
        client.force_authenticate(user=user)
        try:
            with connection.execute_wrapper(trace):
                result = client.patch(
                    section_url(section, "").rstrip("/"),
                    {"config": section.config | {"allowed_instrument_kinds": ["crypto"]}},
                    format="json",
                )
            return result.status_code
        finally:
            connections.close_all()

    def upload() -> int:
        def trace(
            execute: Callable[..., Any], sql: str, params: tuple[Any, ...], many: bool, context: Any
        ) -> Any:
            if " FOR " in sql:
                upload_locks.append((sql, params))
                if workspace_table in sql:
                    upload_entered_lock.set()
            return execute(sql, params, many, context)

        client = APIClient()
        client.force_authenticate(user=user)
        fields: dict[str, Any] = {"file": upload_file()}
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
            with connection.execute_wrapper(trace):
                return client.post(
                    section_url(section, f"imports/{account.pk}"), fields
                ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        narrowing = pool.submit(narrow)
        try:
            assert workspace_locked.wait(10)
            importing = pool.submit(upload)
            assert upload_entered_lock.wait(5)
            assert not importing.done()
        finally:
            release_narrowing.set()
        assert narrowing.result(timeout=12) == importing.result(timeout=12) == 200
    assert workspace_table in narrowing_locks[0] and account_table in narrowing_locks[1]
    assert "ORDER BY 1 ASC FOR NO KEY UPDATE" in upload_locks[0][0]
    assert set(upload_locks[0][1]) == {source.workspace_id, section.workspace_id}
    assert upload_locks[1][0].endswith(f"FOR NO KEY UPDATE OF {account_table}")


def extra_instrument(client: APIClient, section: WorkspaceSection, kind: str, suffix: str) -> Any:
    scheme = "crypto_symbol" if kind == "crypto" else "isin"
    return create_instrument(
        client,
        section,
        kind,
        identifiers=[
            {"scheme": scheme, "value": f"DEMO-{kind.upper()}-{suffix}"},
            {"scheme": "yahoo", "value": f"DEMO-{kind.upper()}-{suffix}-EUR"},
        ],
    )


def test_split_adjusts_carried_quote_on_another_kinds_calendar_date(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    charts: dict[str, dict[str, float]],
) -> None:
    client, _ = api_session
    account = create_account(client, section)
    etf = create_instrument(client, section, "etf")
    crypto = create_instrument(client, section, "crypto")
    create_trade(client, section, movement(account, etf))
    create_trade(client, section, movement(account, crypto, trade_date=END))
    split = client.post(
        section_url(section, "splits"),
        {"instrument_id": etf["id"], "effective_date": "2026-01-18", "ratio": 2},
        format="json",
    )
    assert split.status_code == 200
    charts[etf["ticker"]] = {START: 10, END: 5}
    charts[crypto["ticker"]] = {"2026-01-20": 10, END: 10}
    report = client.get(section_url(section, "performance"), DATES)
    assert [(point["date"], point["value"], point["pnl"]) for point in report.json()["data"]] == [
        (START, 20, 0),
        ("2026-01-20", 20, 0),
        (END, 40, 0),
    ]


@pytest.mark.parametrize("coverage", ["no_quote", "no_market_fx", "no_trade_fx", "late_quote"])
def test_performance_counts_cash_flows_when_market_coverage_starts(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    monkeypatch: pytest.MonkeyPatch,
    coverage: str,
) -> None:
    client, _ = api_session
    account = create_account(client, section)
    stock = create_instrument(client, section, "stock")
    other = extra_instrument(client, section, "stock", "OTHER")
    create_trade(client, section, movement(account, stock))
    other_trade = create_trade(
        client, section, movement(account, other, unit_price="50", net_amount="100")
    )
    if coverage == "no_trade_fx":
        Transaction.objects.filter(pk=other_trade["id"]).update(
            currency="USD", base_net_amount=None, fx_rate_to_base=None, fx_source="pending"
        )

    def chart(ticker: str, **_kwargs: Any) -> tuple[dict[str, str], list[dict[str, Any]]]:
        if ticker == stock["ticker"]:
            return {"currency": "EUR"}, [{"fecha": day, "close": 10} for day in (START, END)]
        if coverage == "no_quote":
            return {"currency": "EUR"}, []
        if coverage == "no_market_fx":
            return {"currency": "USD"}, [{"fecha": START, "close": 50}]
        return {"currency": "EUR"}, [{"fecha": END, "close": 50}]

    def rates(currency: str, *args: Any, **kwargs: Any) -> Any:
        if currency == "USD":
            raise CurrencyConversionError("Synthetic unavailable conversion")
        return rates_to_base(currency, *args, **kwargs)

    monkeypatch.setattr(performance_views, "yahoo_chart", chart)
    monkeypatch.setattr(performance_views, "rates_to_base", rates)
    report = client.get(section_url(section, "performance"), DATES)
    end_value = 120 if coverage == "late_quote" else 20
    assert [
        (point["date"], point["value"], point["invested"], point["pnl"])
        for point in report.json()["data"]
    ] == [(START, 20, 20, 0), (END, end_value, end_value, 0)]


@pytest.mark.parametrize("internal", [False, True])
def test_fund_transfers_respect_section_boundary(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    charts: dict[str, dict[str, float]],
    internal: bool,
) -> None:
    client, _ = api_session
    destination = (
        section
        if internal
        else make_section(section.workspace, "destination", ["fund"], enable_transfers=True)
    )
    sender = create_account(client, section)
    recipient = create_account(client, destination, name="Synthetic recipient")
    fund = create_instrument(client, section, "fund")
    create_trade(client, section, movement(sender, fund))
    outgoing = "2026-01-18"
    incoming = "2026-01-20"
    create_trade(
        client, section, movement(sender, fund, operation_type="transfer_out", trade_date=outgoing)
    )
    create_trade(
        client,
        destination,
        movement(recipient, fund, operation_type="transfer_in", trade_date=incoming),
    )
    charts[fund["ticker"]] = {START: 10, END: 10}

    def values(item: WorkspaceSection, **filters: str) -> dict[str, tuple[float, float]]:
        report = client.get(section_url(item, "performance"), DATES | filters)
        assert report.status_code == 200
        assert all(point["pnl"] == 0 for point in report.json()["data"])
        return {
            point["date"]: (point["value"], point["invested"]) for point in report.json()["data"]
        }

    expected = (20, 20) if internal else (0, 0)
    source = values(section)
    assert source[outgoing] == source[END] == expected
    assert values(destination, account_id=recipient["id"])[END] == (20, 20)
    if internal:
        assert values(section, account_id=sender["id"])[END] == (0, 0)


def test_performance_clamps_invested_after_combining_signed_flows(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    charts: dict[str, dict[str, float]],
) -> None:
    client, _ = api_session
    account = create_account(client, section)
    stock = create_instrument(client, section, "stock")
    crypto = create_instrument(client, section, "crypto")
    create_trade(client, section, movement(account, stock, unit_price="50", net_amount="100"))
    create_trade(
        client,
        section,
        movement(
            account, stock, trade_date=END, operation_type="sell", unit_price="75", net_amount="150"
        ),
    )
    create_trade(client, section, movement(account, crypto, unit_price="75", net_amount="150"))
    charts[stock["ticker"]] = {START: 50, END: 75}
    charts[crypto["ticker"]] = {START: 75, END: 75}
    report = client.get(section_url(section, "performance"), DATES)
    assert report.json()["data"][-1] == {
        "date": END,
        "value": 150,
        "invested": 100,
        "pnl": 50,
        "pnl_percent": 20,
    }


def test_performance_market_scope_query_count_is_constant(
    api_session: tuple[APIClient, User],
    section: WorkspaceSection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_session
    _, account, _ = shared_account(section, Account.Kind.CRYPTO)
    shared = {"id": str(account.pk)}

    def batch_charts(requests: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        return {asset: ({"currency": "EUR"}, [{"fecha": START, "close": 10}]) for asset in requests}

    monkeypatch.setattr(performance_queries, "get_batch_instrument_charts", batch_charts)
    create_trade(client, section, movement(shared, create_instrument(client, section, "crypto")))
    with CaptureQueriesContext(connection) as one:
        first = client.get(section_url(section, "performance"), DATES)
    assert first.json()["data"][-1]["value"] == 20
    for index in range(5):
        extra = extra_instrument(client, section, "crypto", str(index))
        create_trade(client, section, movement(shared, extra))
    with CaptureQueriesContext(connection) as six:
        second = client.get(section_url(section, "performance"), DATES)
    assert second.json()["data"][-1]["value"] == 120
    assert len(one) == len(six)


def test_disabled_splits_allows_readonly_get_and_blocks_writes(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    etf = create_instrument(client, section, "etf")
    created = client.post(
        section_url(section, "splits"),
        {"instrument_id": etf["id"], "effective_date": END, "ratio": 3},
        format="json",
    )
    assert created.status_code == 200
    split_id = created.json()["id"]

    disabled = make_section(section.workspace, "etf-readonly-splits", ["etf"], enable_splits=False)
    listed = client.get(section_url(disabled, "splits"))
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [split_id]
    assert (
        client.post(
            section_url(disabled, "splits"),
            {"instrument_id": etf["id"], "effective_date": START, "ratio": 2},
            format="json",
        ).status_code
        == 400
    )
    assert client.delete(section_url(disabled, f"splits/{split_id}")).status_code == 400


def test_traded_accounts_expose_effective_placement_capabilities(
    api_session: tuple[APIClient, User], section: WorkspaceSection
) -> None:
    client, _ = api_session
    native = create_account(client, section, name="Synthetic native")

    donor = Workspace.objects.create(name="Synthetic donor", slug="cap-donor")
    crypto_owner = make_section(donor, "donor-crypto", ["crypto"])
    crypto_shared = Account.objects.create(
        workspace=donor,
        section=crypto_owner,
        name="Synthetic shared crypto",
        kind=Account.Kind.CRYPTO,
        importer_slug="kraken_spot",
    )
    AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        account=crypto_shared,
        access=AssetShare.Access.EDIT,
    )

    restricted_owner = make_section(
        donor,
        "donor-restricted",
        ["fund", "stock"],
        enable_transfers=False,
        enable_savebacks=False,
    )
    restricted_shared = Account.objects.create(
        workspace=donor,
        section=restricted_owner,
        name="Synthetic shared restricted",
        kind=Account.Kind.FUNDS,
    )
    AssetShare.objects.create(
        target=section.workspace,
        target_section=section,
        account=restricted_shared,
        access=AssetShare.Access.EDIT,
    )

    # Also test an outgoing share narrowing a native account.
    outgoing = create_account(
        client, section, name="Synthetic outgoing", importer_slug="kraken_spot"
    )
    recipient = Workspace.objects.create(name="Synthetic recipient", slug="cap-recipient")
    recipient_crypto = make_section(recipient, "recipient-crypto", ["crypto"])
    AssetShare.objects.create(
        target=recipient,
        target_section=recipient_crypto,
        account_id=outgoing["id"],
    )

    rows = {row["id"]: row for row in client.get(section_url(section, "accounts")).json()}
    assert rows[native["id"]]["allowed_instrument_kinds"] == KINDS
    assert rows[native["id"]]["enable_transfers"] is True
    assert rows[native["id"]]["enable_savebacks"] is True
    assert set(rows[native["id"]]["allowed_importer_slugs"]) == {
        "fund_broker",
        "trade_republic",
        "kraken_spot",
    }

    assert rows[str(crypto_shared.pk)]["allowed_instrument_kinds"] == ["crypto"]
    assert rows[str(crypto_shared.pk)]["enable_transfers"] is False
    assert rows[str(crypto_shared.pk)]["enable_savebacks"] is False
    assert rows[str(crypto_shared.pk)]["allowed_importer_slugs"] == ["kraken_spot"]

    assert rows[str(restricted_shared.pk)]["allowed_instrument_kinds"] == ["fund", "stock"]
    assert rows[str(restricted_shared.pk)]["enable_transfers"] is False
    assert rows[str(restricted_shared.pk)]["enable_savebacks"] is False
    assert set(rows[str(restricted_shared.pk)]["allowed_importer_slugs"]) == {
        "fund_broker",
        "trade_republic",
    }

    assert rows[outgoing["id"]]["allowed_instrument_kinds"] == ["crypto"]
    assert rows[outgoing["id"]]["enable_transfers"] is False
    assert rows[outgoing["id"]]["enable_savebacks"] is False
    assert rows[outgoing["id"]]["allowed_importer_slugs"] == ["kraken_spot"]
