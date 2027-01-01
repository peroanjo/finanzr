"""Shared helpers for creating and addressing WorkspaceSection test fixtures."""

from __future__ import annotations

from typing import Any

from apps.accounts.models import Account
from apps.real_estate.models import RealEstateInvestment
from apps.workspaces.models import AssetShare, Workspace, WorkspaceSection
from apps.workspaces.section_templates import SECTION_TEMPLATES, SectionEngine

TEMPLATE_ACCOUNT_KINDS: dict[str, tuple[str, ...]] = {
    "savings": (Account.Kind.SAVINGS,),
    "investment_accounts": (Account.Kind.MANUAL_INVESTMENT,),
    "funds": (Account.Kind.FUNDS,),
    "stocks_etfs": (Account.Kind.STOCKS,),
    "crypto": (Account.Kind.CRYPTO,),
}


def section_for(
    workspace: Workspace,
    template_key: str,
    *,
    slug: str | None = None,
    bind_unplaced: bool = True,
    include_in_net_worth: bool | None = None,
    include_in_portfolio: bool | None = None,
    config_overrides: dict[str, Any] | None = None,
) -> WorkspaceSection:
    """Return or create a section from a template and bind matching unplaced records."""
    template = SECTION_TEMPLATES[template_key]
    lookup: dict[str, Any] = {"workspace": workspace}
    if slug is not None:
        lookup["slug"] = slug
    else:
        lookup["template_key"] = template_key
    section = WorkspaceSection.objects.filter(**lookup).first()
    if section is None:
        config = {**template.config, **(config_overrides or {})}
        section = WorkspaceSection.objects.create(
            workspace=workspace,
            slug=slug or template_key.replace("_", "-"),
            name=template.labels["en"],
            engine=template.engine,
            patrimony_bucket=template.patrimony_bucket,
            template_key=template_key,
            include_in_net_worth=(
                template.include_in_net_worth
                if include_in_net_worth is None
                else include_in_net_worth
            ),
            include_in_portfolio=(
                template.include_in_portfolio
                if include_in_portfolio is None
                else include_in_portfolio
            ),
            sort_order=workspace.sections.count(),
            config=config,
        )
    if bind_unplaced:
        bind_unplaced_resources(workspace, section, template_key)
    return section


def bind_unplaced_resources(
    workspace: Workspace, section: WorkspaceSection, template_key: str
) -> None:
    """Attach unplaced legacy accounts, projects, and shares to a section."""
    if section.engine == SectionEngine.CASHFLOW_PROJECTS:
        RealEstateInvestment.objects.filter(workspace=workspace, section__isnull=True).update(
            section=section
        )
        AssetShare.objects.filter(
            target=workspace, real_estate__isnull=False, target_section__isnull=True
        ).update(target_section=section)
        return
    kinds = TEMPLATE_ACCOUNT_KINDS.get(template_key, ())
    if not kinds:
        return
    tracking_mode = (
        Account.TrackingMode.BALANCE
        if section.engine == SectionEngine.BALANCE_ACCOUNTS
        else Account.TrackingMode.TRADED
    )
    Account.objects.filter(workspace=workspace, kind__in=kinds, section__isnull=True).update(
        section=section, tracking_mode=tracking_mode
    )
    AssetShare.objects.filter(
        target=workspace, account__kind__in=kinds, target_section__isnull=True
    ).update(target_section=section)


def section_url(section: WorkspaceSection, suffix: str = "") -> str:
    base = f"/api/sections/{section.pk}"
    return f"{base}/{suffix.lstrip('/')}" if suffix else base
