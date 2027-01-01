"""Public workspace section rows and catalog metadata."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypedDict

from django.db.models import Count, IntegerField, OuterRef, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce

from apps.accounts.models import Account
from apps.common.section_preferences import EffectiveSectionPreference
from apps.real_estate.models import RealEstateInvestment
from apps.workspaces.models import AssetShare, Workspace, WorkspaceSection
from apps.workspaces.section_templates import SECTION_TEMPLATES, STARTER_KITS

if TYPE_CHECKING:
    from django_stubs_ext import WithAnnotations


class SectionCounts(TypedDict):
    owned_resource_count: int
    incoming_share_count: int


def section_rows_queryset(
    workspace: Workspace | None = None, *, include_archived: bool = False
) -> QuerySet[WithAnnotations[WorkspaceSection, SectionCounts]]:
    sections = workspace.sections.all() if workspace is not None else WorkspaceSection.objects.all()
    if not include_archived:
        sections = sections.filter(archived_at__isnull=True)
    accounts = Account.objects.filter(section=OuterRef("pk")).order_by().values("section")
    projects = (
        RealEstateInvestment.objects.filter(section=OuterRef("pk")).order_by().values("section")
    )
    shares = (
        AssetShare.objects.filter(target_section=OuterRef("pk")).order_by().values("target_section")
    )
    return sections.annotate(
        owned_resource_count=(
            Coalesce(Subquery(accounts.annotate(n=Count("pk")).values("n")), Value(0))
            + Coalesce(Subquery(projects.annotate(n=Count("pk")).values("n")), Value(0))
        ),
        incoming_share_count=Coalesce(
            Subquery(shares.annotate(n=Count("pk")).values("n")),
            Value(0),
            output_field=IntegerField(),
        ),
    )


def section_row(section: WithAnnotations[WorkspaceSection, SectionCounts]) -> dict[str, Any]:
    return {
        "id": str(section.pk),
        "workspace_id": str(section.workspace_id),
        "name": section.name,
        "slug": section.slug,
        "engine": section.engine,
        "template_key": section.template_key,
        "patrimony_bucket": section.patrimony_bucket,
        "icon": section.icon,
        "color": section.color,
        "sort_order": section.sort_order,
        "include_in_net_worth": section.include_in_net_worth,
        "include_in_portfolio": section.include_in_portfolio,
        "config": section.config,
        "archived_at": section.archived_at,
        "owned_resource_count": section.owned_resource_count,
        "incoming_share_count": section.incoming_share_count,
    }


def section_breakdown_row(
    section: WorkspaceSection, value: float, *, included: bool
) -> dict[str, Any]:
    return {
        "section_id": str(section.pk),
        "slug": section.slug,
        "name": section.name,
        "engine": section.engine,
        "patrimony_bucket": section.patrimony_bucket,
        "icon": section.icon,
        "color": section.color,
        "value": round(value, 2),
        "included": included,
    }


def section_preference_fields(
    prefix: str, preference: EffectiveSectionPreference
) -> dict[str, Any]:
    return {
        f"{prefix}_section_ids": [str(pk) for pk in preference.included_section_ids],
        f"{prefix}_include_manual_assets": preference.include_manual_assets,
        f"{prefix}_preference_scope": preference.source,
    }


def section_catalog(language: str) -> dict[str, Any]:
    return {
        "templates": [
            {
                "key": key,
                "name": template.labels.get(language, template.labels["en"]),
                "description": template.descriptions.get(language, template.descriptions["en"]),
                "engine": template.engine,
                "patrimony_bucket": template.patrimony_bucket,
                "include_in_net_worth": template.include_in_net_worth,
                "include_in_portfolio": template.include_in_portfolio,
                "config": template.config,
            }
            for key, template in SECTION_TEMPLATES.items()
        ],
        "starter_kits": [
            {
                "key": key,
                "name": kit.labels.get(language, kit.labels["en"]),
                "description": kit.descriptions.get(language, kit.descriptions["en"]),
                "template_keys": list(kit.template_keys),
            }
            for key, kit in STARTER_KITS.items()
        ],
    }
