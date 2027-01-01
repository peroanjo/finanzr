from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from django.core.validators import DecimalValidator
from django.db import transaction
from django.db.models import QuerySet

from apps.accounts.models import Account, AccountSnapshot
from apps.market_data.fx import normalize_currency, rate_to_base
from apps.transactions.models import Transaction
from finanzr.domain.investments import monthly_pnl

SNAPSHOT_AMOUNT_QUANTUM = Decimal("0.00000001")
SNAPSHOT_RATE_QUANTUM = Decimal("0.000000000001")


@transaction.atomic
def delete_traded_account(item: Account) -> None:
    """Remove a traded account and its dependent records in order."""
    # ImportBatch and its transactions both protect the account from
    # deletion, so remove dependents in a deterministic order.
    item.transactions.all().delete()
    item.snapshots.all().delete()
    # A valid transaction may have been moved to another account while
    # retaining provenance from this account's import batch. Detach it
    # before deleting the batch, while keeping the moved transaction.
    Transaction.objects.filter(import_batch__account=item).update(import_batch=None)
    item.import_batches.all().delete()
    item.delete()


def upsert_account_snapshot(
    *,
    account: Account,
    snapshot_date: date,
    value: Decimal,
    contribution: Decimal,
    earnings: Decimal | None = None,
    history: QuerySet[AccountSnapshot] | None = None,
) -> AccountSnapshot:
    """Store month-end balances and their workspace-base currency values.

    Missing earnings are derived from the previous snapshot. Callers may
    supply the history queryset already scoped by the request's filters.
    """
    snapshot_date = snapshot_date.replace(
        day=monthrange(snapshot_date.year, snapshot_date.month)[1]
    )
    if earnings is None:
        if history is None:
            history = account.snapshots.all()
        records = [
            {
                "fecha": item.date.isoformat(),
                "cuenta_id": str(item.account_id),
                "valor": item.value,
                "aporte": item.contribution,
            }
            for item in history.filter(account=account)
        ]
        earnings = Decimal(
            str(
                monthly_pnl(
                    records,
                    account_id=account.id,
                    date=snapshot_date.isoformat(),
                    value=value,
                    contribution=contribution,
                    explicit_pnl=None,
                )
            )
        )
    conversion = rate_to_base(
        account.currency,
        account.workspace.base_currency,
        snapshot_date,
        workspace=account.workspace,
    )
    item, _created = AccountSnapshot.objects.update_or_create(
        account=account,
        date=snapshot_date,
        defaults={
            "value": value,
            "contribution": contribution,
            "earnings": earnings,
            "currency": normalize_currency(account.currency),
            "base_currency": normalize_currency(account.workspace.base_currency),
            "base_value": value * conversion.rate,
            "base_contribution": contribution * conversion.rate,
            "base_earnings": earnings * conversion.rate,
            "fx_rate_to_base": conversion.rate,
            "fx_rate_date": conversion.rate_date,
            "fx_source": conversion.source,
        },
    )
    return item


def _section_snapshot_earnings(
    item: AccountSnapshot, value: Decimal, contribution: Decimal, rate: Decimal | None
) -> Decimal:
    """Use the latest comparable close and express the change in the closing currency."""
    earlier = item.account.snapshots.filter(date__lt=item.date).exclude(pk=item.pk)
    for previous in earlier:
        if rate and previous.base_currency == item.base_currency:
            previous_base = previous.base_value
            if previous_base is None:
                if previous.fx_rate_to_base is not None:
                    previous_base = previous.value * previous.fx_rate_to_base
                elif previous.currency == item.base_currency:
                    previous_base = previous.value
            if previous_base is not None:
                return value - previous_base / rate - contribution
        if previous.currency == item.currency:
            return value - previous.value - contribution
    return Decimal(0)


@transaction.atomic
def save_section_snapshot(
    *,
    account: Account,
    snapshot_date: date,
    value: Decimal,
    contribution: Decimal,
    earnings: Decimal | None,
    original: AccountSnapshot | None,
) -> AccountSnapshot:
    """Create a close or update a specific close while retaining its denomination."""
    with localcontext(prec=60, rounding=ROUND_HALF_UP):
        item = original or AccountSnapshot(
            account=account, currency=normalize_currency(account.currency)
        )
        if original is None or item.date != snapshot_date:
            item.base_currency = normalize_currency(account.workspace.base_currency)
            conversion = rate_to_base(
                item.currency, item.base_currency, snapshot_date, workspace=account.workspace
            )
            new_rate = conversion.rate.quantize(SNAPSHOT_RATE_QUANTUM)
            DecimalValidator(24, 12)(new_rate)
            item.fx_rate_to_base = new_rate
            item.fx_rate_date = conversion.rate_date
            item.fx_source = conversion.source
        item.date = snapshot_date
        rate = item.fx_rate_to_base
        if rate is None and item.currency == item.base_currency:
            rate = Decimal(1)
        if earnings is None:
            earnings = _section_snapshot_earnings(item, value, contribution, rate).quantize(
                SNAPSHOT_AMOUNT_QUANTUM
            )

        validate_amount = DecimalValidator(24, 8)
        for field, amount in (
            ("value", value),
            ("contribution", contribution),
            ("earnings", earnings),
        ):
            validate_amount(amount)
            base_field = f"base_{field}"
            if rate is not None:
                converted = (amount * rate).quantize(SNAPSHOT_AMOUNT_QUANTUM)
                validate_amount(converted)
                setattr(item, base_field, converted)
            elif getattr(item, field) != amount:
                setattr(item, base_field, None)
            setattr(item, field, amount)
        item.save(force_insert=original is None, force_update=original is not None)
    return item
