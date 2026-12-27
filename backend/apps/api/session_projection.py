"""The session payload shared by authentication, workspace views, and export."""

from __future__ import annotations

from typing import Any

from django.core.exceptions import ValidationError
from django.db.models import Count
from rest_framework.request import Request

from apps.api.section_projection import (
    section_preference_fields,
    section_row,
    section_rows_queryset,
)
from apps.common.i18n import effective_language, installation_language
from apps.common.models import InstallationSettings
from apps.common.section_preferences import (
    EffectiveSectionPreference,
    effective_overview_sections,
    effective_portfolio_sections,
)
from apps.common.summary_preferences import (
    SUMMARY_SOURCE_KEYS,
    default_summary_sources,
    effective_summary_sources,
    normalize_summary_sources,
)
from apps.users.models import User
from apps.workspaces.models import WorkspaceMembership


def user_payload(user: User, request: Request) -> dict[str, Any]:
    memberships = (
        WorkspaceMembership.objects.select_related("workspace")
        .filter(user=user, workspace__archived_at__isnull=True)
        .annotate(workspace_member_count=Count("workspace__memberships"))
    )
    active_id = request.session.get("active_workspace_id")
    installation = InstallationSettings.load()
    active_membership_item = (
        next(
            (item for item in memberships if str(item.workspace_id) == str(active_id)),
            None,
        )
        or memberships.first()
    )
    if active_membership_item is not None:
        active_id = str(active_membership_item.workspace_id)
        request.session["active_workspace_id"] = active_id
        workspace = active_membership_item.workspace
        summary_sources, summary_scope = effective_summary_sources(user, workspace, installation)
        overview = effective_overview_sections(user, workspace)
        portfolio = effective_portfolio_sections(user, workspace)
        sections = [section_row(section) for section in section_rows_queryset(workspace)]
        needs_onboarding = (
            not workspace.sections.exists()
            and not workspace.accounts.exists()
            and not workspace.real_estate_investments.exists()
            and not workspace.manual_assets.exists()
            and not workspace.asset_shares.exists()
        )
    else:
        summary_sources, summary_scope = default_summary_sources(), "installation"
        overview = EffectiveSectionPreference(
            (), "manual_assets" in summary_sources, "workspace_default"
        )
        portfolio = EffectiveSectionPreference((), True, "workspace_default")
        sections = []
        needs_onboarding = False
    try:
        installation_sources = normalize_summary_sources(installation.default_summary_sources)
    except ValidationError:
        installation_sources = default_summary_sources()
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "language": effective_language(user, request),
        "preferred_language": user.language or None,
        "default_language": installation_language(request),
        "default_crowdfunding_tax_rate": float(installation.default_crowdfunding_tax_rate),
        "sections": sections,
        "needs_onboarding": needs_onboarding,
        **section_preference_fields("overview", overview),
        **section_preference_fields("portfolio", portfolio),
        "default_starter_kit": installation.default_starter_kit,
        "summary_sources": summary_sources,
        "summary_sources_scope": summary_scope,
        "default_summary_sources": installation_sources,
        "summary_source_keys": list(SUMMARY_SOURCE_KEYS),
        "active_workspace_id": active_id,
        "workspaces": [
            {
                "id": str(item.workspace_id),
                "name": item.workspace.name,
                "slug": item.workspace.slug,
                "is_personal": item.workspace.is_personal,
                "is_shared": item.workspace_member_count > 1,
                "base_currency": item.workspace.base_currency,
                "role": item.role,
            }
            for item in memberships
        ],
    }
