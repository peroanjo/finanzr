import hashlib
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
from apps.accounts.models import Account
from apps.imports import services
from apps.imports.models import ImportBatch, ImportIssue
from apps.market_data.models import Instrument, InstrumentIdentifier, WorkspaceInstrument
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceSection
from django.utils.translation import override

pytestmark = pytest.mark.django_db

HEADER = b"txid,pair,time,type,price,cost,fee,vol\n"
TRADE = b"synthetic-buy,BTC/EUR,2026-07-20 12:00:00,buy,100,50,1,0.5\n"
PARTIAL = HEADER + TRADE + b"synthetic-skip,BTC/USD,2026-07-20 12:00:00,buy,100,50,1,0.5\n"


@pytest.fixture
def crypto_account() -> Account:
    workspace = Workspace.objects.create(name="Synthetic personal", slug="synthetic-personal")
    return Account.objects.create(
        workspace=workspace, name="Synthetic crypto", kind=Account.Kind.CRYPTO
    )


def import_crypto(
    account: Account, content: bytes, *, filename: str = "trades.csv", actor: User | None = None
) -> services.FileImportResult:
    return services.import_file(
        account=account,
        actor=actor,
        can_write_catalog=True,
        filename=filename,
        content=content,
        importer_slug="kraken_spot",
        instrument_kind=Instrument.Kind.CRYPTO,
    )


def test_success_persists_batch_transaction_and_fx_snapshot(crypto_account: Account) -> None:
    actor = User.objects.create_user(email="synthetic-importer@example.test")
    content = HEADER + TRADE
    result = import_crypto(crypto_account, content, filename="trades.CSV", actor=actor)

    assert result == services.FileImportResult(imported=1, skipped=0, total=1, skipped_pairs=[])
    batch = ImportBatch.objects.get(account=crypto_account)
    assert batch.workspace_id == crypto_account.workspace_id
    assert batch.created_by == actor
    assert batch.importer_slug == "kraken_spot"
    assert batch.content_sha256 == hashlib.sha256(content).hexdigest()
    assert batch.source_filename.endswith(".csv")
    assert batch.status == ImportBatch.Status.COMPLETED
    assert (batch.imported_rows, batch.skipped_rows, batch.source_rows) == (1, 0, 1)
    assert batch.started_at and batch.completed_at and batch.started_at <= batch.completed_at
    assert not batch.issues.exists()

    trade = Transaction.objects.get(account=crypto_account)
    assert trade.import_batch == batch
    assert trade.external_id == "synthetic-buy"
    assert trade.quantity == Decimal("0.5")
    assert trade.net_amount == trade.base_net_amount == Decimal("51")
    assert trade.currency == trade.base_currency == "EUR"
    assert trade.fx_rate_to_base == Decimal("1")


def test_same_digest_skips_all_source_rows_before_parsing(crypto_account: Account) -> None:
    import_crypto(crypto_account, PARTIAL)
    batch = ImportBatch.objects.get(account=crypto_account)
    assert batch.status == ImportBatch.Status.PARTIAL

    with patch.object(services, "_parse_decoded_source", side_effect=AssertionError):
        duplicate = import_crypto(crypto_account, PARTIAL, filename="same-data.csv")

    assert duplicate == services.FileImportResult(imported=0, skipped=2, total=2, duplicate=True)
    assert ImportBatch.objects.get(account=crypto_account) == batch
    assert Transaction.objects.filter(account=crypto_account).count() == 1
    assert batch.issues.count() == 1


def test_partial_import_persists_localized_issue(crypto_account: Account) -> None:
    with override("en"):
        result = import_crypto(crypto_account, PARTIAL)

    assert result == services.FileImportResult(
        imported=1, skipped=1, total=2, skipped_pairs=["BTC/USD"]
    )
    batch = ImportBatch.objects.get(account=crypto_account)
    assert batch.status == ImportBatch.Status.PARTIAL
    assert (batch.imported_rows, batch.skipped_rows, batch.source_rows) == (1, 1, 2)
    assert Transaction.objects.get(import_batch=batch).external_id == "synthetic-buy"
    issue = ImportIssue.objects.get(batch=batch)
    assert issue.severity == ImportIssue.Severity.WARNING
    assert issue.code == "unsupported_quote_currency"
    assert issue.row_number == 2
    assert issue.value_preview == "BTC/USD"
    assert issue.message == "Only pairs quoted in EUR are supported"


def test_unexpected_record_failure_rolls_back_batch_and_first_trade(
    crypto_account: Account,
) -> None:
    persist_record = services.persist_record

    def fail_on_second(record: dict[str, Any], *args: Any, **kwargs: Any) -> bool:
        if record["operacion_id"] == "synthetic-second":
            first_trade = Transaction.objects.get(account=crypto_account)
            assert first_trade.import_batch is not None
            assert first_trade.import_batch.status == ImportBatch.Status.PROCESSING
            raise RuntimeError("Synthetic persistence failure")
        return persist_record(record, *args, **kwargs)

    second_trade = TRADE.replace(b"synthetic-buy", b"synthetic-second")
    with (
        patch.object(services, "persist_record", side_effect=fail_on_second),
        pytest.raises(RuntimeError, match="Synthetic persistence failure"),
    ):
        import_crypto(crypto_account, HEADER + TRADE + second_trade)

    assert not ImportBatch.objects.filter(account=crypto_account).exists()
    assert not Transaction.objects.filter(account=crypto_account).exists()
    assert not Instrument.objects.exists()


def test_incompatible_section_rejects_import_and_rolls_back_batch(crypto_account: Account) -> None:
    crypto_account.section = WorkspaceSection.objects.create(
        workspace=crypto_account.workspace,
        name="Synthetic ETFs",
        slug="etfs",
        engine="traded_portfolio",
        config={"allowed_instrument_kinds": ["etf"]},
    )
    crypto_account.save(update_fields=("section",))

    with (
        override("en"),
        pytest.raises(services.ImportPersistenceError, match="asset does not belong"),
    ):
        import_crypto(crypto_account, HEADER + TRADE)

    assert not ImportBatch.objects.filter(account=crypto_account).exists()
    assert not crypto_account.transactions.exists()
    assert not Instrument.objects.exists()


@pytest.mark.parametrize(
    ("can_write_catalog", "used_in_other_workspace", "expected_currency"),
    [(False, False, "EUR"), (True, False, "USD"), (True, True, "EUR")],
)
def test_catalog_updates_respect_explicit_permission_and_workspace_scope(
    can_write_catalog: bool, used_in_other_workspace: bool, expected_currency: str
) -> None:
    workspace = Workspace.objects.create(
        name="Synthetic owner", slug="synthetic-owner", base_currency="USD"
    )
    other_workspace = Workspace.objects.create(name="Synthetic shared", slug="synthetic-shared")
    account = Account.objects.create(
        workspace=workspace, name="Synthetic funds", kind=Account.Kind.FUNDS
    )
    instrument = Instrument.objects.create(
        kind=Instrument.Kind.FUND, name="Synthetic fund", quote_currency="EUR"
    )
    InstrumentIdentifier.objects.create(
        instrument=instrument, scheme=InstrumentIdentifier.Scheme.ISIN, value="ES0000000001"
    )
    if used_in_other_workspace:
        WorkspaceInstrument.objects.create(workspace=other_workspace, instrument=instrument)
    content = (
        b"2026-01-02;2026-01-04;synthetic-fund-buy;Synthetic market;"
        b"SUSCRIPCION;ES0000000001;Synthetic fund;10;USD;2;20\n"
    )

    result = services.import_file(
        account=account,
        actor=None,
        can_write_catalog=can_write_catalog,
        filename="funds.csv",
        content=content,
        importer_slug="fund_broker",
        instrument_kind=Instrument.Kind.FUND,
    )

    assert result == services.FileImportResult(imported=1, skipped=0, total=1)
    instrument.refresh_from_db()
    assert instrument.quote_currency == expected_currency
    trade = Transaction.objects.get(account=account)
    assert trade.instrument == instrument
    assert trade.currency == "USD"
    assert ImportBatch.objects.get(account=account).workspace == workspace


@pytest.mark.parametrize(
    ("filename", "content", "error", "message"),
    [
        ("trades.txt", b"\xff", services.InvalidImportFormat, "Unsupported extension: .txt"),
        ("trades.csv", b"\xff", services.ImportDecodeError, "The file must be UTF-8 encoded"),
        (
            "trades.csv",
            b"txid\nsynthetic-bad\n",
            services.ImportParseError,
            "Required columns are missing from row 1",
        ),
    ],
)
def test_invalid_input_raises_typed_error_without_batch(
    crypto_account: Account,
    filename: str,
    content: bytes,
    error: type[services.ImportServiceError],
    message: str,
) -> None:
    with override("en"), pytest.raises(error, match=message):
        import_crypto(crypto_account, content, filename=filename)

    assert not ImportBatch.objects.filter(account=crypto_account).exists()
