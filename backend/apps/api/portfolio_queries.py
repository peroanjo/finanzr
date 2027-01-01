from __future__ import annotations

from apps.api.sharing import visible_resources_for_workspace
from apps.portfolio.models import ManualAsset
from apps.workspaces.models import Workspace


def summary_manual_assets_for_workspace(current_workspace: Workspace) -> list[ManualAsset]:
    """Count canonical records once; matching attributes do not prove identity."""
    return list(
        visible_resources_for_workspace(current_workspace, ManualAsset)
        .filter(archived_at__isnull=True)
        .select_related("provider")
    )
