"""Canonical workspace row lock order for operations involving multiple workspaces."""

from uuid import UUID

from apps.workspaces.models import Workspace


def lock_workspaces(*workspace_ids: UUID) -> None:
    list(
        Workspace.objects.select_for_update(no_key=True)
        .filter(pk__in=workspace_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
