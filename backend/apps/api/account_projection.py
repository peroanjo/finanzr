from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import Any
from uuid import UUID

from apps.accounts.models import Account
from apps.workspaces.models import Workspace, WorkspaceMembership


def workspace_display_names(workspaces: Iterable[Workspace]) -> dict[UUID, str]:
    by_id = {ws.pk: ws for ws in workspaces}
    owner_label_ids = {
        ws_id for ws_id, ws in by_id.items() if ws.is_personal or ws.slug == "personal"
    }
    member_counts: dict[UUID, int] = defaultdict(int)
    owners: dict[UUID, list[str]] = defaultdict(list)
    if owner_label_ids:
        for workspace_id, role, display_name in WorkspaceMembership.objects.filter(
            workspace_id__in=owner_label_ids,
        ).values_list("workspace_id", "role", "user__display_name"):
            member_counts[workspace_id] += 1
            if role != WorkspaceMembership.Role.OWNER:
                continue
            name = display_name.strip()
            owners[workspace_id].append("" if "@" in name else name)

    labels = {workspace_id: names[0] for workspace_id, names in owners.items() if len(names) == 1}
    return {
        ws_id: (
            labels.get(ws_id, "")
            if ws.is_personal or (ws.slug == "personal" and member_counts[ws_id] == 1)
            else ws.name
        )
        for ws_id, ws in by_id.items()
    }


def account_responses(
    accounts: list[Account], project: Callable[[Account], dict[str, Any]]
) -> list[dict[str, Any]]:
    names = workspace_display_names(account.workspace for account in accounts)
    return [
        {
            **project(account),
            "workspace_id": str(account.workspace_id),
            "workspace_name": names.get(account.workspace_id, ""),
        }
        for account in accounts
    ]
