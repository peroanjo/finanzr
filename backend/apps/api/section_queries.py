"""Batched resource reads for workspace reports driven by section placement."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from decimal import Decimal
from typing import TYPE_CHECKING, Any, NamedTuple, cast
from uuid import UUID

from django.db.models import OuterRef, QuerySet, Subquery

from apps.accounts.models import Account, AccountSnapshot
from apps.api.real_estate_projection import real_estate_row
from apps.api.report_fx import ReportFx
from apps.api.sharing import SectionPlacement, placed_section_resources, unplaced_resources
from apps.common.models import InstallationSettings
from apps.market_data.fx import CurrencyConversionError
from apps.market_data.models import Instrument
from apps.real_estate.models import RealEstateInvestment
from apps.workspaces.models import Workspace, WorkspaceSection
from apps.workspaces.section_templates import SectionEngine

if TYPE_CHECKING:
    from django_stubs_ext import WithAnnotations


def active_report_sections(workspace: Workspace) -> list[WorkspaceSection] | None:
    """Distinguish a legacy workspace from a workspace with only archived sections."""
    sections = list(workspace.sections.all())
    if not sections:
        return None
    return [section for section in sections if section.archived_at is None]


def section_accounts(
    workspace: Workspace,
    sections: Iterable[WorkspaceSection],
    *,
    unplaced: QuerySet[Account] | None = None,
) -> QuerySet[WithAnnotations[Account, SectionPlacement]]:
    accounts = placed_section_resources(
        workspace, Account, (section.pk for section in sections), unplaced=unplaced
    )
    return cast(
        "QuerySet[WithAnnotations[Account, SectionPlacement]]",
        accounts.filter(archived_at__isnull=True).select_related("provider", "workspace"),
    )


def section_projects(
    workspace: Workspace, sections: Iterable[WorkspaceSection], *, include_unplaced: bool
) -> list[tuple[UUID | None, dict[str, Any]]]:
    ids = [section.pk for section in sections if section.engine == SectionEngine.CASHFLOW_PROJECTS]
    unplaced = unplaced_resources(workspace, RealEstateInvestment) if include_unplaced else None
    projects = (
        placed_section_resources(workspace, RealEstateInvestment, ids, unplaced=unplaced)
        .filter(archived_at__isnull=True)
        .select_related("provider", "section")
        .prefetch_related("cash_flows")
        .order_by("-start_date", "name", "id")
    )
    tax_rate = InstallationSettings.load().default_crowdfunding_tax_rate
    return [
        (project.visible_section_id, real_estate_row(project, default_tax_rate=tax_rate))
        for project in cast(
            "QuerySet[WithAnnotations[RealEstateInvestment, SectionPlacement]]", projects
        )
    ]


def traded_calculator_kind(kind: str) -> str:
    return Instrument.Kind.STOCK if kind == Instrument.Kind.ETF else kind


class SnapshotAmounts(NamedTuple):
    value: Decimal | None
    contribution: Decimal | None
    earnings: Decimal | None


def snapshot_base_amounts(snapshot: AccountSnapshot, fx: ReportFx) -> SnapshotAmounts:
    """Keep recorded base amounts and convert missing amounts in the owner's context."""
    base_amounts = SnapshotAmounts(
        snapshot.base_value, snapshot.base_contribution, snapshot.base_earnings
    )
    if None not in base_amounts:
        return base_amounts
    native_amounts = (snapshot.value, snapshot.contribution, snapshot.earnings)
    try:
        rate = fx.conversion(
            snapshot.account.workspace,
            snapshot.currency or snapshot.account.currency,
            snapshot.date,
        ).rate
    except CurrencyConversionError:
        return base_amounts
    return SnapshotAmounts(
        *(
            base if base is not None else native * rate
            for base, native in zip(base_amounts, native_amounts, strict=True)
        )
    )


def latest_section_snapshots(
    account_ids: Iterable[UUID], fx: ReportFx
) -> Iterator[tuple[AccountSnapshot, Decimal]]:
    """Yield the latest base-currency value per account, as in Overview history."""
    snapshots = AccountSnapshot.objects.select_related("account__workspace")
    latest = (
        AccountSnapshot.objects.filter(account_id=OuterRef("account_id"))
        .order_by("-date")
        .values("pk")[:1]
    )
    unusable: dict[UUID, UUID] = {}
    for snapshot in snapshots.filter(account_id__in=tuple(account_ids), pk=Subquery(latest)):
        value = snapshot_base_amounts(snapshot, fx).value
        if value is None:
            unusable[snapshot.account_id] = snapshot.pk
        else:
            yield snapshot, value
    if not unusable:
        return

    # Read history in one query, limited to accounts whose newest snapshot was unusable.
    older = snapshots.filter(account_id__in=unusable).exclude(pk__in=unusable.values())
    for snapshot in older.order_by("account_id", "-date").iterator():
        if snapshot.account_id not in unusable:
            continue
        value = snapshot_base_amounts(snapshot, fx).value
        if value is not None:
            yield snapshot, value
            del unusable[snapshot.account_id]
            if not unusable:
                break
