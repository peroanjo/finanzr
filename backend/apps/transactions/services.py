from __future__ import annotations

from decimal import Decimal, DecimalException, localcontext
from typing import Any

from django.core.validators import DecimalValidator
from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from apps.accounts.models import Account
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import Instrument
from apps.transactions.currency import conversion_snapshot
from apps.transactions.models import Transaction
from apps.transactions.operations import calculation_operation_label
from finanzr.domain.savebacks import is_trade_republic_saveback

TRADED_MANUAL_OPERATIONS = {
    Transaction.OperationType.BUY: (Transaction.OperationType.BUY, Transaction.CashFlowType.NONE),
    Transaction.OperationType.SELL: (Transaction.OperationType.SELL, Transaction.CashFlowType.NONE),
}


TRANSACTION_EXTERNAL_ID_CONSTRAINT = "transaction_external_id_unique"


FUND_MANUAL_OPERATIONS = {
    Transaction.OperationType.BUY: (
        Transaction.OperationType.BUY,
        Transaction.CashFlowType.CONTRIBUTION,
    ),
    Transaction.OperationType.TRANSFER_IN: (
        Transaction.OperationType.TRANSFER_IN,
        Transaction.CashFlowType.INTERNAL,
    ),
    Transaction.OperationType.TRANSFER_OUT: (
        Transaction.OperationType.TRANSFER_OUT,
        Transaction.CashFlowType.INTERNAL,
    ),
    Transaction.OperationType.SELL: (
        Transaction.OperationType.SELL,
        Transaction.CashFlowType.WITHDRAWAL,
    ),
}


def _is_transaction_external_id_conflict(error: IntegrityError) -> bool:
    """Recognize only the scoped external-id uniqueness constraint."""
    cause = error.__cause__
    constraint_name = getattr(getattr(cause, "diag", None), "constraint_name", None)
    if constraint_name:
        return str(constraint_name) == TRANSACTION_EXTERNAL_ID_CONSTRAINT

    error_text = " ".join(str(part) for part in (cause, error) if part).casefold()
    if TRANSACTION_EXTERNAL_ID_CONSTRAINT.casefold() in error_text:
        return True
    if "unique constraint failed:" not in error_text:
        return False
    table = Transaction._meta.db_table.casefold()
    return f"{table}.account_id" in error_text and f"{table}.external_id" in error_text


class ManualTransactionError(ValueError):
    """A manual transaction violates a business rule."""

    def __init__(self, message: object) -> None:
        self.public_message = str(message)
        super().__init__(self.public_message)


class ProviderIDConflict(ManualTransactionError):
    """The target account already contains this provider transaction."""


def manual_operation(kind: str, operation: str) -> tuple[str, str]:
    operations = (
        FUND_MANUAL_OPERATIONS if kind == Instrument.Kind.FUND else TRADED_MANUAL_OPERATIONS
    )
    if operation not in operations:
        raise ManualTransactionError(_("The transaction type is not valid"))
    return operations[Transaction.OperationType(operation)]


def validate_transaction_move(item: Transaction | None, account: Account) -> None:
    if item is not None and item.account.workspace_id != account.workspace_id:
        raise ManualTransactionError(_("Transactions cannot move between owning workspaces"))


def save_manual_transaction(
    *,
    kind: str,
    account: Account,
    instrument: Instrument,
    data: dict[str, Any],
    item: Transaction | None = None,
    preserve_conversion: bool = False,
    preserve_saveback: bool = False,
    persist_fx_override: bool = False,
    validate_precision: bool = False,
) -> Transaction:
    """Save a manual edit using validated native fields and resolved resources."""
    operation_type, cash_flow_type = manual_operation(kind, data["operation_type"])
    validate_transaction_move(item, account)
    if instrument.kind != kind:
        raise ManualTransactionError(_("The asset does not belong in this section"))

    trade_date = data["trade_date"]
    settlement_date = data.get("settlement_date")
    quantity = data["quantity"]
    unit_price = data["unit_price"]
    amount = data["net_amount"]
    fee = data.get("fee", Decimal("0"))
    if quantity <= 0 or (unit_price is not None and unit_price < 0) or amount < 0 or fee < 0:
        raise ManualTransactionError(_("Quantity, price, amount, and fee must be positive"))

    creating = item is None
    previous_values = (
        {field.attname: getattr(item, field.attname) for field in item._meta.concrete_fields}
        if item is not None
        else {}
    )
    previous_account_id = item.account_id if item is not None else None
    if (
        item is not None
        and previous_account_id != account.id
        and item.external_id is not None
        and Transaction.objects.filter(account=account, external_id=item.external_id)
        .exclude(pk=item.pk)
        .exists()
    ):
        raise ProviderIDConflict(
            _("A transaction with this provider ID already exists in the target account")
        )
    if item is None:
        # Manual transactions have no provider identity.  The model UUID is
        # their sole public and persistent identity.
        item = Transaction()
    item.account = account
    if previous_account_id is not None and previous_account_id != account.id:
        item.import_batch = None
    item.instrument = instrument
    item.trade_date = trade_date
    item.settlement_date = settlement_date
    item.operation_type = operation_type
    item.cash_flow_type = cash_flow_type
    item.quantity = quantity
    item.unit_price = unit_price
    item.net_amount = amount
    item.fee = fee
    provider = account.provider
    provider_name = provider.name if provider else account.provider_label
    requested_saveback = data.get("is_saveback", False) in {
        True,
        "1",
        "true",
        "True",
    }
    if not preserve_saveback:
        item.is_saveback = kind in {Instrument.Kind.STOCK, Instrument.Kind.ETF} and (
            is_trade_republic_saveback(provider_name, requested_saveback)
        )
    if "market" in data:
        item.market = str(data["market"])
    if not preserve_conversion:
        try:
            currency = normalize_currency(
                data.get("currency") or (item.currency if not creating else account.currency)
            )
            conversion = conversion_snapshot(
                account=account,
                currency=currency,
                trade_date=trade_date,
                settlement_date=settlement_date,
                unit_price=unit_price if unit_price is not None else Decimal(0),
                net_amount=amount,
                fee=fee,
                provided_rate=data.get("fx_rate_to_base"),
                provided_rate_date=data.get("fx_rate_date"),
                provided_source=str(data.get("fx_source") or "manual"),
                persist_override=persist_fx_override,
                allow_pending=False,
            )
        except CurrencyConversionError as exc:
            raise ManualTransactionError(exc.public_message) from exc
        except ValueError as exc:
            raise ManualTransactionError(_("Invalid currency or conversion values")) from exc
        item.currency = currency
        item.base_currency = conversion["base_currency"]
        item.base_unit_price = conversion["base_unit_price"] if unit_price is not None else None
        item.base_net_amount = conversion["base_net_amount"]
        item.base_fee = conversion["base_fee"]
        item.fx_rate_to_base = conversion["fx_rate_to_base"]
        item.fx_rate_date = conversion["fx_rate_date"]
        item.fx_source = conversion["fx_source"]
    if validate_precision:
        try:
            with localcontext() as context:
                context.prec = 48
                for field, places in (
                    ("base_unit_price", 10),
                    ("base_net_amount", 8),
                    ("base_fee", 8),
                    ("fx_rate_to_base", 12),
                ):
                    if (value := getattr(item, field)) is not None:
                        rounded = value.quantize(Decimal(1).scaleb(-places))
                        DecimalValidator(24, places)(rounded)
        except DecimalException as exc:
            raise ManualTransactionError(_("The conversion exceeds the supported range")) from exc
    if item.external_id is None:
        item.provider_operation_type = calculation_operation_label(instrument.kind, operation_type)
        if creating or previous_values["instrument_id"] != instrument.pk:
            item.raw_metadata = {
                **item.raw_metadata,
                "legacy_name": instrument.name,
                "manual": True,
            }
    try:
        # The precheck avoids the common query, while this atomic save closes
        # the race with another import or edit claiming the same provider ID.
        with transaction.atomic():
            if creating:
                item.save()
            else:
                changed = [
                    field
                    for field, value in previous_values.items()
                    if getattr(item, field) != value
                ]
                if changed:
                    item.save(update_fields=changed)
    except IntegrityError as exc:
        if not _is_transaction_external_id_conflict(exc):
            raise
        raise ProviderIDConflict(
            _("A transaction with this provider ID already exists in the target account")
        ) from exc
    return item
