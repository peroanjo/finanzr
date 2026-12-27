"""Decode, parse, and persist account transaction imports."""

from __future__ import annotations

import csv
import hashlib
import io
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.models import Account
from apps.imports.models import ImportBatch, ImportIssue
from apps.market_data.fx import CurrencyConversionError
from apps.market_data.locking import instrument_identifier_lock_keys, lock_logical_keys
from apps.market_data.models import Instrument, InstrumentIdentifier
from apps.transactions.currency import conversion_snapshot, transaction_currency
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.locking import lock_workspaces
from apps.workspaces.models import Workspace, WorkspaceSection
from finanzr.importers import (
    BaseImporter,
    ImportContext,
    ImporterError,
    ImportResult,
    InputKind,
    importers,
)

MAX_IMPORT_ROWS = 20_000


class ImportServiceError(ImporterError):
    """An import failure that can be shown to the user."""


class InvalidImportFormat(ImportServiceError):
    """The importer does not accept the file extension."""


class ImportDecodeError(ImportServiceError):
    """The file could not be decoded using the importer's encoding."""


class ImportParseError(ImportServiceError):
    """The decoded file could not be parsed."""


class ImportPersistenceError(ImportServiceError):
    """A record could not be persisted due to a known import error."""


@dataclass(frozen=True)
class PreparedImport:
    importer: BaseImporter
    extension: str
    raw: bytes
    decoded: str


@dataclass(frozen=True)
class FileImportResult:
    imported: int
    skipped: int
    total: int
    duplicate: bool = False
    skipped_pairs: list[str] | None = None


def prepare_import(
    *, filename: str, read_content: Callable[[], bytes], importer_slug: str
) -> PreparedImport:
    """Check the format and decode the file using the active translation context."""
    extension = Path(filename).suffix.casefold()
    importer = importers.get(importer_slug)
    if extension not in importer.accepted_extensions:
        raise InvalidImportFormat(
            _("Unsupported extension: %(extension)s") % {"extension": extension}
        )
    content = read_content()
    try:
        decoded = importer.decode(content, extension)
    except ImporterError as exc:
        raise ImportDecodeError(exc.public_message) from exc
    return PreparedImport(importer, extension, content, decoded)


def _parse_decoded_source(importer: BaseImporter, content: str, account_id: str) -> ImportResult:
    if importer.input_kind == InputKind.TEXT:
        return importer.parse(content, ImportContext(account_id=account_id))
    records = list(csv.DictReader(io.StringIO(content)))
    if len(records) > MAX_IMPORT_ROWS:
        raise ImporterError(
            _("The file exceeds the limit of %(max_rows)s rows") % {"max_rows": MAX_IMPORT_ROWS}
        )
    return importer.parse(records, ImportContext(account_id=account_id))


@transaction.atomic
def instrument(
    record: dict[str, Any],
    kind: str,
    currency: str = "EUR",
    current_workspace: Workspace | None = None,
    *,
    allow_catalog_update: bool = True,
) -> Instrument:
    is_crypto = kind == Instrument.Kind.CRYPTO
    scheme = "crypto_symbol" if is_crypto else "isin"
    key = "symbol" if is_crypto else "isin"
    value = str(record[key]).strip().upper()
    ticker = f"{value}-EUR" if is_crypto else None
    lock_keys = list(instrument_identifier_lock_keys(scheme, value))
    if ticker:
        lock_keys.extend(instrument_identifier_lock_keys("yahoo", ticker))
    lock_logical_keys(lock_keys)
    identity = (
        InstrumentIdentifier.objects.select_related("instrument")
        .select_for_update(no_key=True)
        .filter(scheme=scheme, value=value, venue="")
        .first()
    )
    if identity:
        locked_instrument = Instrument.objects.select_for_update(no_key=True).get(
            pk=identity.instrument_id
        )
        used_elsewhere = bool(
            current_workspace
            and (
                locked_instrument.workspace_links.exclude(workspace=current_workspace).exists()
                or locked_instrument.transactions.exclude(
                    account__workspace=current_workspace
                ).exists()
            )
        )
        if (
            allow_catalog_update
            and not used_elsewhere
            and locked_instrument.quote_currency == "EUR"
            and currency != "EUR"
        ):
            locked_instrument.quote_currency = currency
            locked_instrument.save(update_fields=("quote_currency", "updated_at"))
        return locked_instrument
    if (
        ticker
        and InstrumentIdentifier.objects.select_for_update()
        .filter(scheme="yahoo", value=ticker, venue="")
        .exists()
    ):
        raise ImportPersistenceError("The crypto ticker is already owned by another instrument")
    name = str(record.get("nombre_activo") or record.get("nombre_fondo") or value)
    item = Instrument.objects.create(kind=kind, name=name, quote_currency=currency)
    InstrumentIdentifier.objects.create(
        instrument=item, scheme=scheme, value=value, is_primary=True
    )
    if is_crypto:
        InstrumentIdentifier.objects.create(
            instrument=item, scheme="yahoo", value=f"{value}-EUR", is_primary=True
        )
    return item


FUND_OPERATIONS = {
    "SUSCRIPCION": ("buy", "contribution"),
    "SUSCR.POR TRASPASO I": ("transfer_in", "internal"),
    "REEMB.POR TRASPASO I": ("transfer_out", "internal"),
    "REEMBOLSO": ("sell", "withdrawal"),
}
FUND_TRANSFER_LABELS = {
    label for label, (_operation, flow) in FUND_OPERATIONS.items() if flow == "internal"
}


def _validate_section_operations(
    records: list[dict[str, Any]], sections: tuple[WorkspaceSection | None, ...]
) -> None:
    if any(record["tipo_operacion"] in FUND_TRANSFER_LABELS for record in records) and any(
        section is not None and not section.config.get("enable_transfers") for section in sections
    ):
        raise ImportPersistenceError(_("Transfers are disabled for this account in this section"))
    if any(record.get("es_saveback") for record in records) and any(
        section is not None and not section.config.get("enable_savebacks") for section in sections
    ):
        raise ImportPersistenceError(_("Savebacks are disabled for this account in this section"))


def persist_record(
    record: dict[str, Any],
    account: Account,
    kind: str,
    batch: ImportBatch,
    *,
    allow_catalog_update: bool = True,
) -> bool:
    operation_label = str(record["tipo_operacion"])
    operation, cash_flow = FUND_OPERATIONS.get(
        operation_label,
        ("buy" if operation_label.casefold() == "compra" else "sell", "none"),
    )
    currency = transaction_currency(record, account)
    trade_date = date.fromisoformat(str(record["fecha_operacion"])[:10])
    settlement_date = (
        date.fromisoformat(str(record.get("fecha_liquidacion"))[:10])
        if record.get("fecha_liquidacion")
        else None
    )
    unit_price = Decimal(str(record.get("precio_neto") or record.get("precio_compra") or 0))
    net_amount = Decimal(str(record["importe_neto"]))
    fee = Decimal(str(record.get("comision") or 0))
    try:
        conversion = conversion_snapshot(
            account=account,
            currency=currency,
            trade_date=trade_date,
            settlement_date=settlement_date,
            unit_price=abs(unit_price),
            net_amount=abs(net_amount),
            fee=abs(fee),
        )
    except CurrencyConversionError as exc:
        raise ImportPersistenceError(exc.public_message) from exc
    _, created = Transaction.objects.update_or_create(
        account=account,
        external_id=str(record["operacion_id"]),
        defaults={
            "instrument": instrument(
                record, kind, currency, account.workspace, allow_catalog_update=allow_catalog_update
            ),
            "import_batch": batch,
            "trade_date": trade_date,
            "settlement_date": settlement_date,
            "operation_type": operation,
            "cash_flow_type": cash_flow,
            "quantity": Decimal(str(record["titulos"])).copy_abs(),
            "unit_price": unit_price.copy_abs(),
            "net_amount": net_amount.copy_abs(),
            "fee": fee.copy_abs(),
            "currency": currency,
            **conversion,
            "market": str(record.get("mercado") or ""),
            "is_saveback": bool(record.get("es_saveback", False)),
            "provider_operation_type": operation_label,
            "raw_metadata": {
                "legacy_name": record.get("nombre_activo") or record.get("nombre_fondo") or ""
            },
        },
    )
    return created


def import_file(
    *,
    account: Account,
    actor: User | None,
    can_write_catalog: bool,
    filename: str,
    content: bytes,
    importer_slug: str,
    instrument_kind: str,
) -> FileImportResult:
    """Import a raw file for an already-authorized account."""
    source = prepare_import(
        filename=filename, read_content=lambda: content, importer_slug=importer_slug
    )
    return import_prepared_file(
        source,
        account=account,
        actor=actor,
        can_write_catalog=can_write_catalog,
        instrument_kind=instrument_kind,
    )


@transaction.atomic
def import_prepared_file(
    source: PreparedImport,
    *,
    account: Account,
    actor: User | None,
    can_write_catalog: bool,
    instrument_kind: str,
    current_workspace_id: UUID | None = None,
    authorize: Callable[[Account], WorkspaceSection | None] | None = None,
) -> FileImportResult:
    """Run deduplication, parsing, and atomic persistence for an authorized account."""
    owner_id = account.workspace_id
    lock_workspaces(owner_id, current_workspace_id or owner_id)
    try:
        account = (
            Account.objects.select_related("workspace", "section")
            .select_for_update(no_key=True, of=("self",))
            .get(pk=account.pk, workspace_id=owner_id)
        )
    except Account.DoesNotExist as exc:
        raise ImportPersistenceError(_("The visible accounts changed. Try again.")) from exc
    target_section = authorize(account) if authorize is not None else None
    digest = hashlib.sha256(source.raw).hexdigest()
    existing = ImportBatch.objects.filter(
        workspace=account.workspace,
        account=account,
        importer_slug=source.importer.slug,
        content_sha256=digest,
        status__in={ImportBatch.Status.COMPLETED, ImportBatch.Status.PARTIAL},
    ).first()
    if existing:
        return FileImportResult(
            imported=0, skipped=existing.source_rows, total=existing.source_rows, duplicate=True
        )
    try:
        parsed = _parse_decoded_source(source.importer, source.decoded, str(account.pk))
    except ImporterError as exc:
        raise ImportParseError(exc.public_message) from exc
    _validate_section_operations(parsed.records, (target_section, account.section))
    with transaction.atomic():
        batch = ImportBatch.objects.create(
            workspace=account.workspace,
            account=account,
            created_by=actor,
            importer_slug=source.importer.slug,
            source_filename=f"{uuid.uuid4().hex}{source.extension}",
            content_sha256=digest,
            status=ImportBatch.Status.PROCESSING,
            source_rows=parsed.imported + parsed.skipped,
            started_at=timezone.now(),
        )
        try:
            imported = sum(
                persist_record(
                    record,
                    account,
                    instrument_kind,
                    batch,
                    allow_catalog_update=can_write_catalog,
                )
                for record in parsed.records
            )
        except ValidationError as exc:
            raise ImportPersistenceError(exc.messages[0]) from exc
        ImportIssue.objects.bulk_create(
            [
                ImportIssue(
                    batch=batch,
                    severity=issue.severity,
                    code=issue.code,
                    message=issue.message,
                    row_number=issue.row_number,
                    value_preview=(issue.value or "")[:120],
                )
                for issue in parsed.issues
            ]
        )
        batch.imported_rows = imported
        batch.skipped_rows = parsed.skipped + parsed.imported - imported
        batch.status = ImportBatch.Status.PARTIAL if parsed.issues else ImportBatch.Status.COMPLETED
        batch.completed_at = timezone.now()
        batch.save()

    return FileImportResult(
        imported=imported,
        skipped=batch.skipped_rows,
        total=batch.source_rows,
        skipped_pairs=(
            parsed.metadata.get("skipped_pairs", [])
            if source.importer.slug == "kraken_spot"
            else None
        ),
    )
