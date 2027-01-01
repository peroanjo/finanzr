from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.db.models import FilteredRelation, Q, QuerySet
from rest_framework.request import Request

from apps.accounts.models import Account
from apps.api.sharing import visible_accounts, visible_accounts_for_workspace
from apps.api.transaction_projection import (
    CalculationTransaction,
    calculation_identifier_scheme,
    calculation_row,
)
from apps.market_data.models import (
    Instrument,
)
from apps.transactions.models import Transaction
from apps.workspaces.models import Workspace


def transaction_queryset(
    request: Request, kind: str, selected_account: Account | None = None
) -> QuerySet[Transaction]:
    queryset = (
        Transaction.objects.select_related("account", "instrument")
        .prefetch_related("account__provider", "instrument__identifiers")
        .filter(account__in=visible_accounts(request), instrument__kind=kind)
    )
    if selected_account is not None:
        queryset = queryset.filter(account=selected_account)
    return queryset


def transaction_calculation_rows(
    request: Request, kind: str, selected_account: Account | None = None
) -> list[dict[str, Any]]:
    return _transaction_calculation_rows(visible_accounts(request), kind, selected_account)


def transaction_calculation_rows_for_workspace(
    current_workspace: Workspace,
    kind: str,
    selected_account: Account | None = None,
    *,
    accounts: QuerySet[Account] | None = None,
) -> list[dict[str, Any]]:
    if accounts is None:
        accounts = visible_accounts_for_workspace(current_workspace)
    return _transaction_calculation_rows(accounts, kind, selected_account)


def _transaction_calculation_rows(
    accounts: QuerySet[Account], kind: str, selected_account: Account | None
) -> list[dict[str, Any]]:
    """Return private legacy-shaped rows for pure position calculations."""
    queryset = Transaction.objects.filter(account__in=accounts, instrument__kind=kind)
    if selected_account is not None:
        queryset = queryset.filter(account=selected_account)
    # Account display columns come from the same statement, including the
    # optional provider, so filtering to a single account costs no extra read.
    transactions = cast(
        list[CalculationTransaction],
        list(
            queryset.order_by("trade_date", "created_at", "pk").values_list(
                *CalculationTransaction._fields, named=True
            )
        ),
    )
    if not transactions:
        return []

    instrument_ids = {item.instrument_id for item in transactions}
    # Fetch names and default-venue identities together, including instruments
    # that have no canonical identifier yet.
    instrument_rows = (
        Instrument.objects.filter(pk__in=instrument_ids)
        .annotate(
            canonical_identifier=FilteredRelation(
                "identifiers",
                condition=Q(
                    identifiers__scheme=calculation_identifier_scheme(kind), identifiers__venue=""
                ),
            )
        )
        .order_by()
        .values_list("pk", "name", "canonical_identifier__value")
    )
    instruments: dict[UUID, tuple[str, str]] = {}
    for instrument_id, name, identity in instrument_rows:
        # Match the canonical selector's Python ordering across database collations.
        identity = identity if identity is not None else ""
        if instrument_id not in instruments or identity < instruments[instrument_id][1]:
            instruments[instrument_id] = (name, identity)

    rows = []
    for item in transactions:
        instrument = instruments.get(item.instrument_id)
        if instrument is None:
            continue
        name, identity = instrument
        rows.append(
            calculation_row(
                item,
                kind=kind,
                identity=identity,
                instrument_name=name,
                account_name=item.account__name,
                platform=(
                    item.account__provider__name
                    if item.account__provider__name is not None
                    else item.account__provider_label
                ),
            )
        )
    return rows
