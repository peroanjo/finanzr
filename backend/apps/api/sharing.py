"""Central resource visibility and effective permissions for shared workspaces."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from itertools import chain
from typing import TYPE_CHECKING, TypedDict
from uuid import UUID

from django.db.models import Case, F, OuterRef, Q, QuerySet, Subquery, UUIDField, When
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request

from apps.accounts.models import Account
from apps.api.context import active_membership, workspace
from apps.market_data.models import StockSplit, WorkspaceFxOverride, WorkspaceMarketPriceOverride
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.workspaces.models import AssetShare, Workspace, WorkspaceSection

if TYPE_CHECKING:
    from django_stubs_ext import WithAnnotations


def visible_resources[Resource: (Account, ManualAsset, RealEstateInvestment)](
    request: Request, model: type[Resource]
) -> QuerySet[Resource]:
    return visible_resources_for_workspace(workspace(request), model)


def visible_resources_for_workspace[Resource: (Account, ManualAsset, RealEstateInvestment)](
    current: Workspace, model: type[Resource]
) -> QuerySet[Resource]:
    # Currency equality is checked on granting and again on reading, protecting
    # historical base amounts even if a workspace is subsequently reconfigured.
    return model.objects.filter(
        Q(workspace=current)
        | Q(
            shares__target=current,
            workspace__archived_at__isnull=True,
            workspace__base_currency=current.base_currency,
        )
    ).distinct()


def visible_accounts(request: Request) -> QuerySet[Account]:
    return visible_accounts_for_workspace(workspace(request))


def visible_accounts_for_workspace(current: Workspace) -> QuerySet[Account]:
    return visible_resources_for_workspace(current, Account)


def require_resource_write(
    request: Request,
    item: Account | ManualAsset | RealEstateInvestment,
    *,
    delete_resource: bool = False,
) -> None:
    membership = active_membership(request)
    if membership.role == "viewer":
        raise PermissionDenied()
    if item.workspace_id == membership.workspace_id:
        return
    field = {Account: "account", ManualAsset: "manual_asset", RealEstateInvestment: "real_estate"}[
        type(item)
    ]
    if (
        delete_resource
        or not AssetShare.objects.filter(
            target=membership.workspace, access=AssetShare.Access.EDIT, **{field: item}
        ).exists()
    ):
        raise PermissionDenied()


def instrument_sources_for_workspace(
    current: Workspace, instrument_id: UUID | str, accounts: QuerySet[Account] | None = None
) -> list[Workspace]:
    """Return only owners of eligible accounts containing this instrument."""
    if accounts is None:
        accounts = visible_accounts_for_workspace(current)
    owner_ids = accounts.filter(transactions__instrument_id=instrument_id).values("workspace_id")
    return list(Workspace.objects.filter(pk__in=owner_ids).order_by("pk"))


def market_scope(
    request: Request, instrument_id: UUID | str | None, *, write: bool = False
) -> Workspace:
    return market_scope_for_workspace(workspace(request), instrument_id, write=write)


def market_scope_for_workspace(
    current: Workspace,
    instrument_id: UUID | str | None,
    *,
    write: bool = False,
    accounts: QuerySet[Account] | None = None,
) -> Workspace:
    """Keep manual quotes and corporate actions in their original workspace."""
    if instrument_id is None:
        return current
    pk = UUID(str(instrument_id))
    owners = instrument_sources_for_workspace(current, pk, accounts)
    selected = _market_scopes_from_owners(current, {pk: owners})[pk]
    if write and (len(owners) > 1 or selected.pk != current.pk):
        # A record grant does not authorize changes to workspace-wide settings.
        raise PermissionDenied()
    return selected


def _market_scopes_from_owners(
    current: Workspace, owners_by_instrument: dict[UUID, list[Workspace]]
) -> dict[UUID, Workspace]:
    scopes, conflicts = _resolve_market_scopes(current, owners_by_instrument)
    if conflicts:
        raise ValidationError({"error": _("Shared accounts have conflicting market settings")})
    return scopes


def _resolve_market_scopes(
    current: Workspace, owners_by_instrument: dict[UUID, list[Workspace]]
) -> tuple[dict[UUID, Workspace], dict[UUID, list[Workspace]]]:
    shared_ids = {pk for pk, owners in owners_by_instrument.items() if len(owners) > 1}
    owner_ids = {owner.pk for pk in shared_ids for owner in owners_by_instrument[pk]}
    splits: dict[tuple[UUID, UUID], list[tuple[date, Decimal]]] = defaultdict(list)
    prices: dict[tuple[UUID, UUID], list[tuple[datetime, Decimal, str]]] = defaultdict(list)
    rates: dict[UUID, list[tuple[str, str, date, Decimal]]] = defaultdict(list)
    conflicts = {}
    if shared_ids:
        for owner_id, pk, day, ratio in (
            StockSplit.objects.filter(workspace_id__in=owner_ids, instrument_id__in=shared_ids)
            .order_by("effective_date")
            .values_list("workspace_id", "instrument_id", "effective_date", "ratio")
        ):
            splits[owner_id, pk].append((day, ratio))
        for owner_id, pk, quoted_at, close, currency in WorkspaceMarketPriceOverride.objects.filter(
            workspace_id__in=owner_ids, instrument_id__in=shared_ids
        ).values_list("workspace_id", "instrument_id", "quoted_at", "close", "currency"):
            prices[owner_id, pk].append((quoted_at, close, currency))
        for owner_id, quote, base, day, rate in (
            WorkspaceFxOverride.objects.filter(workspace_id__in=owner_ids)
            .order_by("quote_currency", "base_currency", "rate_date")
            .values_list("workspace_id", "quote_currency", "base_currency", "rate_date", "rate")
        ):
            rates[owner_id].append((quote, base, day, rate))
        # Compare each owner's FX overrides once, then compare per-instrument settings.
        fx_groups: dict[tuple[tuple[str, str, date, Decimal], ...], int] = {}
        fx_signature = {
            owner_id: fx_groups.setdefault(tuple(rates[owner_id]), len(fx_groups))
            for owner_id in owner_ids
        }
        for pk in shared_ids:
            signatures = {
                (tuple(splits[owner.pk, pk]), tuple(prices[owner.pk, pk]), fx_signature[owner.pk])
                for owner in owners_by_instrument[pk]
            }
            if len(signatures) > 1:
                conflicts[pk] = owners_by_instrument[pk]

    scopes = {
        pk: next((owner for owner in owners if owner.pk == current.pk), owners[0])
        if owners
        else current
        for pk, owners in owners_by_instrument.items()
    }
    return scopes, conflicts


def visible_market_rows_for_workspace[Row: (StockSplit, WorkspaceMarketPriceOverride)](
    current: Workspace, model: type[Row], accounts: QuerySet[Account] | None = None
) -> QuerySet[Row]:
    """Apply each visible instrument's canonical market context exactly once."""
    scopes = market_scopes_for_workspace(current, accounts=accounts)
    return _market_rows(model, scopes.items(), Q(workspace=current) & ~Q(instrument_id__in=scopes))


def market_scopes_for_workspace(
    current: Workspace,
    instrument_ids: Iterable[UUID] | None = None,
    *,
    accounts: QuerySet[Account] | None = None,
) -> dict[UUID, Workspace]:
    """Resolve canonical owners in bulk for the instruments used by a report."""
    return _market_scopes_from_owners(
        current, _instrument_owners(current, instrument_ids, accounts)
    )


def export_market_scopes(
    current: Workspace, instrument_ids: Iterable[UUID], accounts: QuerySet[Account]
) -> tuple[dict[UUID, Workspace], dict[UUID, list[Workspace]]]:
    """Keep conflicted owners available for exporting their individual market records."""
    return _resolve_market_scopes(current, _instrument_owners(current, instrument_ids, accounts))


def _instrument_owners(
    current: Workspace, instrument_ids: Iterable[UUID] | None, accounts: QuerySet[Account] | None
) -> dict[UUID, list[Workspace]]:
    if accounts is None:
        accounts = visible_accounts_for_workspace(current)
    ids = set(instrument_ids) if instrument_ids is not None else None
    if ids is None:
        accounts = accounts.filter(transactions__isnull=False)
    else:
        accounts = accounts.filter(transactions__instrument_id__in=ids)
    rows = list(
        accounts.order_by().values_list("transactions__instrument_id", "workspace_id").distinct()
    )
    owners_by_instrument: dict[UUID, list[Workspace]] = {pk: [] for pk in ids or ()}
    owners = Workspace.objects.in_bulk({owner_id for _instrument_id, owner_id in rows})
    for instrument_id, owner_id in sorted(rows):
        owners_by_instrument.setdefault(instrument_id, []).append(owners[owner_id])
    return owners_by_instrument


def scoped_market_rows[Row: (StockSplit, WorkspaceMarketPriceOverride)](
    model: type[Row],
    scopes: dict[UUID, Workspace],
    *,
    conflicting_owners: dict[UUID, list[Workspace]] | None = None,
) -> QuerySet[Row]:
    conflicts = (
        (instrument_id, owner)
        for instrument_id, owners in (conflicting_owners or {}).items()
        for owner in owners
    )
    return _market_rows(model, chain(scopes.items(), conflicts), Q(pk__in=[]))


def _market_rows[Row: (StockSplit, WorkspaceMarketPriceOverride)](
    model: type[Row], scopes: Iterable[tuple[UUID, Workspace]], condition: Q
) -> QuerySet[Row]:
    instruments_by_owner: dict[UUID, list[UUID]] = defaultdict(list)
    for instrument_id, owner in scopes:
        instruments_by_owner[owner.pk].append(instrument_id)
    for owner_id, instruments in instruments_by_owner.items():
        condition |= Q(workspace_id=owner_id, instrument_id__in=instruments)
    return model.objects.filter(condition)


def unplaced_resources[Resource: (Account, RealEstateInvestment)](
    current: Workspace, model: type[Resource]
) -> QuerySet[Resource]:
    """Read legacy records and grants that have never been placed in this workspace."""
    return (
        model.objects.filter(archived_at__isnull=True)
        .filter(
            Q(workspace=current, section__isnull=True)
            | Q(
                shares__target=current,
                shares__target_section__isnull=True,
                workspace__archived_at__isnull=True,
                workspace__base_currency=current.base_currency,
            )
        )
        .distinct()
    )


class SectionPlacement(TypedDict):
    visible_section_id: UUID | None


def placed_section_resources[Resource: (Account, RealEstateInvestment)](
    current: Workspace,
    model: type[Resource],
    sections: Iterable[UUID],
    *,
    unplaced: QuerySet[Resource] | None = None,
) -> QuerySet[WithAnnotations[Resource, SectionPlacement]]:
    section_ids = tuple(sections)
    # A grant has at most one placement per resource and target. Use that
    # placement only for shared resources, so a canonical record counts once.
    resource_field = "account_id" if model is Account else "real_estate_id"
    placement = AssetShare.objects.filter(
        target=current, target_section_id__in=section_ids, **{resource_field: OuterRef("pk")}
    ).values("target_section_id")
    eligible = Q(visible_section_id__in=section_ids)
    if unplaced is not None:
        eligible |= Q(pk__in=unplaced.order_by().values("pk"))
    return model.objects.annotate(
        visible_section_id=Case(
            When(workspace=current, then=F("section_id")),
            When(
                workspace__archived_at__isnull=True,
                workspace__base_currency=current.base_currency,
                then=Subquery(placement),
            ),
            output_field=UUIDField(),
        )
    ).filter(eligible)


def visible_section_accounts(current: Workspace, section: WorkspaceSection) -> QuerySet[Account]:
    if section.workspace_id != current.pk:
        return Account.objects.none()
    return placed_section_resources(current, Account, (section.pk,))


def visible_section_real_estate(
    current: Workspace, section: WorkspaceSection
) -> QuerySet[RealEstateInvestment]:
    if section.workspace_id != current.pk:
        return RealEstateInvestment.objects.none()
    return placed_section_resources(current, RealEstateInvestment, (section.pk,))
