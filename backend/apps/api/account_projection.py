from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any
from uuid import UUID

from apps.accounts.models import Account
from apps.api.projection import provider_name
from apps.workspaces.models import WorkspaceMembership
from finanzr.importers import importers


def account_row(account: Account) -> dict[str, Any]:
    """Return the native public projection for a traded account.

    ``external_id`` remains storage for imported legacy data, but it is not a
    public identity.  Account primary keys are UUIDs for every traded API
    consumer, including rows created from an older installation.
    """

    importer_name = ""
    if account.importer_slug:
        try:
            importer_name = importers.get(account.importer_slug).display_name
        except KeyError:
            importer_name = account.importer_slug
    row = {
        "id": str(account.id),
        "name": account.name,
        "platform": provider_name(account),
        "type": account.subtype,
        "currency": account.currency,
        "importer_slug": account.importer_slug,
        "importer_name": importer_name,
    }
    return row


def account_responses(
    accounts: list[Account], project: Callable[[Account], dict[str, Any]]
) -> list[dict[str, Any]]:
    owner_label_ids = {
        account.workspace_id
        for account in accounts
        if account.workspace.is_personal or account.workspace.slug == "personal"
    }
    member_counts: dict[UUID, int] = defaultdict(int)
    owners: dict[UUID, list[str]] = defaultdict(list)
    for workspace_id, role, display_name in WorkspaceMembership.objects.filter(
        workspace_id__in=owner_label_ids,
    ).values_list("workspace_id", "role", "user__display_name"):
        member_counts[workspace_id] += 1
        if role != WorkspaceMembership.Role.OWNER:
            continue
        name = display_name.strip()
        owners[workspace_id].append("" if "@" in name else name)

    labels = {workspace_id: names[0] for workspace_id, names in owners.items() if len(names) == 1}
    return [
        {
            **project(account),
            "workspace_id": str(account.workspace_id),
            "workspace_name": (
                labels.get(account.workspace_id, "")
                if account.workspace.is_personal
                or (
                    account.workspace.slug == "personal"
                    and member_counts[account.workspace_id] == 1
                )
                else account.workspace.name
            ),
        }
        for account in accounts
    ]
