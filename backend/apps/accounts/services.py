from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import QuerySet

from apps.accounts.models import Account, AccountSnapshot
from apps.market_data.fx import normalize_currency, rate_to_base
from apps.transactions.models import Transaction
from finanzr.domain.investments import monthly_pnl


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
