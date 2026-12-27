"""Resolve and store per-user workspace section selections."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.workspaces.models import Workspace, WorkspaceSection

from .models import (
    InstallationSettings,
    PortfolioPreference,
    SummaryPreference,
    parse_included_section_ids,
)
from .summary_preferences import (
    effective_summary_sources,
    installation_summary_sources,
    normalize_summary_sources,
)

if TYPE_CHECKING:
    from apps.users.models import User


@dataclass(frozen=True)
class EffectiveSectionPreference:
    included_section_ids: tuple[UUID, ...]
    include_manual_assets: bool
    source: Literal["personal", "workspace_default"]


def _active_selection(workspace: Workspace, section_ids: Iterable[UUID | str]) -> tuple[UUID, ...]:
    requested = {str(section_id) for section_id in section_ids}
    if not requested:
        return ()
    return tuple(
        section_id
        for section_id in workspace.sections.filter(archived_at__isnull=True).values_list(
            "id", flat=True
        )
        if str(section_id) in requested
    )


def _effective_sections(
    workspace: Workspace,
    preference: SummaryPreference | PortfolioPreference | None,
    default_field: Literal["include_in_net_worth", "include_in_portfolio"],
) -> EffectiveSectionPreference:
    if preference is not None:
        try:
            selected = parse_included_section_ids(preference.included_section_ids)
        except ValidationError:
            pass
        else:
            return EffectiveSectionPreference(
                _active_selection(workspace, selected),
                preference.include_manual_assets,
                "personal",
            )
    defaults: dict[str, bool] = {default_field: True}
    section_ids = workspace.sections.filter(archived_at__isnull=True, **defaults).values_list(
        "id", flat=True
    )
    include_manual = default_field == "include_in_portfolio" or (
        "manual_assets" in installation_summary_sources(InstallationSettings.objects.first())
    )
    return EffectiveSectionPreference(tuple(section_ids), include_manual, "workspace_default")


def effective_overview_sections(user: User, workspace: Workspace) -> EffectiveSectionPreference:
    preference = SummaryPreference.objects.filter(user=user, workspace=workspace).first()
    if preference is None or preference.uses_section_ids:
        return _effective_sections(workspace, preference, "include_in_net_worth")
    if workspace.sections.exists():
        # Legacy clients can select a source before all of its records have a
        # section. Resolve the current placement without discarding that choice.
        from apps.workspaces.section_services import classic_section_ids_by_source

        try:
            sources = normalize_summary_sources(preference.included_sources)
        except ValidationError:
            pass
        else:
            section_ids = classic_section_ids_by_source(workspace)
            selected = (section_id for key in sources for section_id in section_ids.get(key, []))
            return EffectiveSectionPreference(
                _active_selection(workspace, selected),
                "manual_assets" in sources,
                "personal",
            )
    return _effective_sections(workspace, None, "include_in_net_worth")


def effective_portfolio_sections(
    user: User | None, workspace: Workspace
) -> EffectiveSectionPreference:
    preference = (
        PortfolioPreference.objects.filter(user=user, workspace=workspace).first()
        if user is not None
        else None
    )
    return _effective_sections(workspace, preference, "include_in_portfolio")


@transaction.atomic
def save_overview_section_preference(
    user: User,
    workspace: Workspace,
    section_ids: Iterable[UUID | str] | None,
    include_manual_assets: bool = True,
) -> None:
    Workspace.objects.select_for_update().get(pk=workspace.pk)
    preferences = SummaryPreference.objects.filter(user=user, workspace=workspace)
    if section_ids is None:
        preferences.delete()
        return
    selected = [str(section_id) for section_id in _active_selection(workspace, section_ids)]
    preference = preferences.first()
    if preference is None:
        legacy_sources, _source = effective_summary_sources(user, workspace)
        preference = SummaryPreference(
            user=user, workspace=workspace, included_sources=legacy_sources
        )
    preference.included_section_ids = selected
    preference.include_manual_assets = include_manual_assets
    preference.uses_section_ids = True
    preference.save()


@transaction.atomic
def save_portfolio_section_preference(
    user: User,
    workspace: Workspace,
    section_ids: Iterable[UUID | str] | None,
    include_manual_assets: bool = True,
) -> None:
    Workspace.objects.select_for_update().get(pk=workspace.pk)
    if section_ids is None:
        PortfolioPreference.objects.filter(user=user, workspace=workspace).delete()
        return
    PortfolioPreference.objects.update_or_create(
        user=user,
        workspace=workspace,
        defaults={
            "included_section_ids": [
                str(section_id) for section_id in _active_selection(workspace, section_ids)
            ],
            "include_manual_assets": include_manual_assets,
        },
    )


@transaction.atomic
def include_new_section_in_creator_preferences(user: User, section: WorkspaceSection) -> None:
    if section.archived_at is not None:
        return
    Workspace.objects.select_for_update().get(pk=section.workspace_id)
    if section.include_in_net_worth:
        overview = SummaryPreference.objects.filter(
            user=user, workspace_id=section.workspace_id, uses_section_ids=True
        ).first()
        if overview:
            _append_section(overview, section)
    if section.include_in_portfolio:
        portfolio = PortfolioPreference.objects.filter(
            user=user, workspace_id=section.workspace_id
        ).first()
        if portfolio:
            _append_section(portfolio, section)


def _append_section(
    preference: SummaryPreference | PortfolioPreference, section: WorkspaceSection
) -> None:
    try:
        selected = parse_included_section_ids(preference.included_section_ids)
    except ValidationError:
        # A malformed override inherits defaults, which already include this new section.
        return
    if section.id not in selected:
        preference.included_section_ids = [*preference.included_section_ids, str(section.id)]
        preference.save(update_fields=("included_section_ids", "updated_at"))
