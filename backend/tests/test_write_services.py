from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from apps.accounts.models import Account, AccountSnapshot
from apps.accounts.services import delete_traded_account, upsert_account_snapshot
from apps.imports.models import ImportBatch, ImportIssue
from apps.market_data import services as catalog_services
from apps.market_data.identifier_validation import InstrumentIdentifierError
from apps.market_data.models import (
    Instrument,
    InstrumentIdentifier,
    WorkspaceFxOverride,
    WorkspaceInstrument,
)
from apps.transactions import services as transaction_services
from apps.transactions.models import Transaction
from apps.workspaces.models import Workspace

pytestmark = pytest.mark.django_db

TRADE_DATE = date(2026, 2, 12)
MONTH_END = date(2026, 2, 28)


@pytest.fixture
def workspace() -> Workspace:
    return Workspace.objects.create(
        name="Synthetic workspace", slug="synthetic", base_currency="EUR"
    )


@pytest.fixture
def traded_accounts(workspace: Workspace) -> tuple[Account, Account]:
    origin = Account.objects.create(
        workspace=workspace, kind=Account.Kind.STOCKS, name="Synthetic origin", currency="USD"
    )
    target = Account.objects.create(
        workspace=workspace, kind=Account.Kind.STOCKS, name="Synthetic target", currency="USD"
    )
    return origin, target


@pytest.fixture
def imported_trade(traded_accounts: tuple[Account, Account]) -> Transaction:
    origin, _ = traded_accounts
    instrument = Instrument.objects.create(kind=Instrument.Kind.STOCK, name="Synthetic stock")
    batch = ImportBatch.objects.create(
        account=origin, workspace=origin.workspace, importer_slug="synthetic"
    )
    return Transaction.objects.create(
        account=origin,
        instrument=instrument,
        import_batch=batch,
        external_id="synthetic-trade-1",
        trade_date=TRADE_DATE,
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("2"),
        unit_price=Decimal("50"),
        net_amount=Decimal("100"),
        fee=Decimal("1"),
        currency="USD",
        provider_operation_type="Synthetic provider operation",
    )


def trade_fields() -> dict[str, Any]:
    return {
        "trade_date": TRADE_DATE,
        "settlement_date": MONTH_END,
        "operation_type": Transaction.OperationType.BUY,
        "quantity": Decimal("2"),
        "unit_price": Decimal("50"),
        "net_amount": Decimal("100"),
        "fee": Decimal("1"),
        "currency": "USD",
        "fx_rate_to_base": Decimal("0.8"),
        "fx_source": "synthetic",
    }


def test_transaction_service_rejects_move_to_colliding_provider_id(
    traded_accounts: tuple[Account, Account], imported_trade: Transaction
) -> None:
    origin, target = traded_accounts
    batch_id = imported_trade.import_batch_id
    Transaction.objects.create(
        account=target,
        instrument=imported_trade.instrument,
        external_id=imported_trade.external_id,
        trade_date=TRADE_DATE,
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("1"),
        net_amount=Decimal("50"),
    )

    with pytest.raises(transaction_services.ProviderIDConflict):
        transaction_services.save_manual_transaction(
            kind=Instrument.Kind.STOCK,
            account=target,
            instrument=imported_trade.instrument,
            data=trade_fields(),
            item=imported_trade,
        )

    imported_trade.refresh_from_db()
    assert imported_trade.account_id == origin.id
    assert imported_trade.import_batch_id == batch_id
    assert imported_trade.fx_rate_to_base is None


def test_transaction_service_detaches_batch_and_persists_fx_on_move(
    traded_accounts: tuple[Account, Account], imported_trade: Transaction
) -> None:
    _, target = traded_accounts
    saved = transaction_services.save_manual_transaction(
        kind=Instrument.Kind.STOCK,
        account=target,
        instrument=imported_trade.instrument,
        data=trade_fields(),
        item=imported_trade,
    )

    saved.refresh_from_db()
    assert saved.pk == imported_trade.pk
    assert saved.account_id == target.id
    assert saved.import_batch_id is None
    assert saved.external_id == "synthetic-trade-1"
    assert saved.provider_operation_type == "Synthetic provider operation"
    assert (saved.currency, saved.base_currency) == ("USD", "EUR")
    assert saved.base_unit_price == Decimal("40")
    assert saved.base_net_amount == Decimal("80")
    assert saved.base_fee == Decimal("0.8")
    assert saved.fx_rate_to_base == Decimal("0.8")
    assert saved.fx_rate_date == MONTH_END
    assert saved.fx_source == "synthetic"


def test_transaction_service_creates_saveback_with_fx_snapshot(
    traded_accounts: tuple[Account, Account],
) -> None:
    account, _ = traded_accounts
    account.provider_label = "Synthetic Trade Republic"
    account.save(update_fields=("provider_label",))
    instrument = Instrument.objects.create(kind=Instrument.Kind.STOCK, name="Synthetic stock")

    saved = transaction_services.save_manual_transaction(
        kind=Instrument.Kind.STOCK,
        account=account,
        instrument=instrument,
        data={**trade_fields(), "is_saveback": True},
    )

    saved.refresh_from_db()
    assert saved.is_saveback
    assert saved.external_id is None
    assert saved.raw_metadata == {"legacy_name": "Synthetic stock", "manual": True}
    assert saved.base_net_amount == Decimal("80")
    assert saved.fx_rate_date == MONTH_END


def identifier(scheme: str, value: str) -> dict[str, Any]:
    return {"scheme": scheme, "value": value, "venue": "", "is_primary": True}


def test_catalog_service_links_existing_asset_and_rejects_cross_workspace_changes(
    workspace: Workspace,
) -> None:
    other = Workspace.objects.create(name="Synthetic second workspace", slug="synthetic-second")
    isin = identifier("isin", "XS0000000001")
    asset = catalog_services.create_instrument(
        workspace, Instrument.Kind.STOCK, {"name": "Synthetic stock", "identifiers": [isin]}
    )

    with pytest.raises(catalog_services.SharedCatalogConflict):
        catalog_services.create_instrument(
            other,
            Instrument.Kind.STOCK,
            {"name": "Synthetic other", "identifiers": [isin, identifier("yahoo", "SYNTH.A")]},
        )
    assert not asset.workspace_links.filter(workspace=other).exists()

    linked = catalog_services.create_instrument(
        other, Instrument.Kind.STOCK, {"name": "Synthetic alternate", "identifiers": [isin]}
    )
    assert linked.pk == asset.pk
    assert set(asset.workspace_links.values_list("workspace_id", flat=True)) == {
        workspace.id,
        other.id,
    }
    with pytest.raises(catalog_services.SharedCatalogConflict):
        catalog_services.update_instrument(workspace, asset, {"name": "Synthetic edit"})

    asset.refresh_from_db()
    assert asset.name == "Synthetic stock"
    assert list(asset.identifiers.values_list("value", flat=True)) == ["XS0000000001"]


def test_catalog_service_rejects_identifiers_owned_by_different_assets(
    workspace: Workspace,
) -> None:
    first_isin = identifier("isin", "XS0000000001")
    first = catalog_services.create_instrument(
        workspace,
        Instrument.Kind.STOCK,
        {"name": "Synthetic first", "identifiers": [first_isin, identifier("yahoo", "SYNTH.A")]},
    )
    second_yahoo = identifier("yahoo", "SYNTH.B")
    catalog_services.create_instrument(
        workspace,
        Instrument.Kind.STOCK,
        {
            "name": "Synthetic second",
            "identifiers": [identifier("isin", "XS0000000002"), second_yahoo],
        },
    )

    with pytest.raises(catalog_services.CatalogWriteError, match="different assets"):
        catalog_services.create_instrument(
            workspace,
            Instrument.Kind.STOCK,
            {"name": "Synthetic conflicting", "identifiers": [first_isin, second_yahoo]},
        )
    with pytest.raises(catalog_services.CatalogWriteError, match="another asset"):
        catalog_services.update_instrument(
            workspace, first, {"name": "Synthetic edit", "identifiers": [second_yahoo]}
        )

    first.refresh_from_db()
    assert first.name == "Synthetic first"
    assert first.identifiers.get(scheme="yahoo").value == "SYNTH.A"
    assert Instrument.objects.count() == 2


@pytest.mark.parametrize(
    ("kind", "provided_earnings", "expected_earnings"),
    [
        (Account.Kind.SAVINGS, Decimal("5"), Decimal("5")),
        (Account.Kind.MANUAL_INVESTMENT, None, Decimal("30")),
    ],
)
def test_snapshot_service_upserts_month_end_and_captures_fx(
    workspace: Workspace,
    kind: str,
    provided_earnings: Decimal | None,
    expected_earnings: Decimal,
) -> None:
    account = Account.objects.create(
        workspace=workspace, name="Synthetic snapshot account", kind=kind, currency="USD"
    )
    AccountSnapshot.objects.create(account=account, date=date(2026, 1, 31), value=Decimal("100"))
    WorkspaceFxOverride.objects.create(
        workspace=workspace,
        quote_currency="USD",
        base_currency="EUR",
        rate_date=MONTH_END,
        rate=Decimal("0.8"),
        source="synthetic",
    )
    previous_same_month = AccountSnapshot.objects.create(
        account=account, date=MONTH_END, value=Decimal("120")
    )

    saved = upsert_account_snapshot(
        account=account,
        snapshot_date=TRADE_DATE,
        value=Decimal("150"),
        contribution=Decimal("20"),
        earnings=provided_earnings,
    )

    saved.refresh_from_db()
    assert saved.pk == previous_same_month.pk
    assert saved.date == MONTH_END
    assert saved.earnings == expected_earnings
    assert (saved.currency, saved.base_currency) == ("USD", "EUR")
    assert saved.base_value == Decimal("120")
    assert saved.base_contribution == Decimal("16")
    assert saved.base_earnings == expected_earnings * Decimal("0.8")
    assert saved.fx_rate_to_base == Decimal("0.8")
    assert saved.fx_rate_date == MONTH_END
    assert saved.fx_source == "synthetic"


def test_delete_traded_account_rolls_back_cleanup_and_detaches_surviving_trade(
    traded_accounts: tuple[Account, Account],
    imported_trade: Transaction,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    origin, target = traded_accounts
    origin_id = origin.id
    batch = imported_trade.import_batch
    assert batch is not None
    issue = ImportIssue.objects.create(
        batch=batch, severity=ImportIssue.Severity.WARNING, code="synthetic"
    )
    snapshot = AccountSnapshot.objects.create(account=origin, date=MONTH_END, value=Decimal("100"))
    survivor = Transaction.objects.create(
        account=target,
        import_batch=batch,
        instrument=imported_trade.instrument,
        trade_date=TRADE_DATE,
        operation_type=Transaction.OperationType.BUY,
        quantity=Decimal("1"),
        net_amount=Decimal("50"),
    )

    def fail_delete(self: Account) -> None:
        raise RuntimeError("synthetic delete failure")

    with monkeypatch.context() as patch:
        patch.setattr(Account, "delete", fail_delete)
        with pytest.raises(RuntimeError, match="synthetic delete failure"):
            delete_traded_account(origin)

    assert Account.objects.filter(pk=origin_id).exists()
    assert Transaction.objects.filter(pk=imported_trade.pk).exists()
    assert AccountSnapshot.objects.filter(pk=snapshot.pk).exists()
    assert ImportBatch.objects.filter(pk=batch.pk).exists()
    assert ImportIssue.objects.filter(pk=issue.pk).exists()
    survivor.refresh_from_db()
    assert survivor.import_batch_id == batch.id

    delete_traded_account(origin)

    assert not Account.objects.filter(pk=origin_id).exists()
    assert not Transaction.objects.filter(pk=imported_trade.pk).exists()
    assert not AccountSnapshot.objects.filter(pk=snapshot.pk).exists()
    assert not ImportBatch.objects.filter(pk=batch.pk).exists()
    assert not ImportIssue.objects.filter(pk=issue.pk).exists()
    survivor.refresh_from_db()
    assert survivor.account_id == target.id
    assert survivor.import_batch_id is None


def test_create_instrument_rejects_missing_canonical_identifier_without_persisting(
    workspace: Workspace,
) -> None:
    with pytest.raises(InstrumentIdentifierError):
        catalog_services.create_instrument(
            workspace,
            Instrument.Kind.STOCK,
            {
                "name": "Synthetic Yahoo Only",
                "quote_currency": "EUR",
                "identifiers": [
                    {
                        "scheme": InstrumentIdentifier.Scheme.YAHOO,
                        "value": "SYNTH.MC",
                        "venue": "",
                        "is_primary": True,
                    }
                ],
            },
        )

    assert Instrument.objects.count() == 0
    assert WorkspaceInstrument.objects.count() == 0


def test_catalog_services_return_prefetched_identifiers_snapshot(workspace: Workspace) -> None:
    created = catalog_services.create_instrument(
        workspace,
        Instrument.Kind.STOCK,
        {
            "name": "Synthetic Prefetch Stock",
            "quote_currency": "EUR",
            "identifiers": [
                {
                    "scheme": InstrumentIdentifier.Scheme.ISIN,
                    "value": "es0100000099",
                    "venue": "",
                    "is_primary": True,
                }
            ],
        },
    )
    assert "identifiers" in getattr(created, "_prefetched_objects_cache", {})
    assert [row.value for row in created.identifiers.all()] == ["ES0100000099"]

    updated = catalog_services.update_instrument(
        workspace,
        created,
        {
            "quote_currency": "USD",
            "identifiers": [
                {
                    "scheme": InstrumentIdentifier.Scheme.YAHOO,
                    "value": "SYNTH-PRE.US",
                    "venue": "",
                    "is_primary": True,
                }
            ],
        },
    )
    assert "identifiers" in getattr(updated, "_prefetched_objects_cache", {})
    assert {row.value for row in updated.identifiers.all()} == {"ES0100000099", "SYNTH-PRE.US"}
