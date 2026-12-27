from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from django.db import transaction
from django.db.models import Case, F, OuterRef, Q, QuerySet, Subquery, UUIDField, When
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account, AccountSnapshot
from apps.api.budget_queries import budget_rows
from apps.api.context import active_membership, workspace
from apps.api.market_data_projection import instrument_row, price_row
from apps.api.market_queries import selected_prices_in_scopes
from apps.api.market_views import _stock_split_row
from apps.api.overview_queries import overview_calculation
from apps.api.portfolio_projection import manual_asset_row
from apps.api.projection import number, provider_name
from apps.api.real_estate_projection import real_estate_row
from apps.api.report_fx import ReportFx
from apps.api.request_data import payload
from apps.api.section_projection import section_row, section_rows_queryset
from apps.api.section_queries import snapshot_base_amounts
from apps.api.session_projection import user_payload
from apps.api.sharing import (
    SectionPlacement,
    export_market_scopes,
    scoped_market_rows,
    visible_accounts_for_workspace,
    visible_resources,
    visible_resources_for_workspace,
)
from apps.audit.models import AuditEvent
from apps.common.models import InstallationSettings
from apps.common.section_preferences import (
    effective_overview_sections,
    effective_portfolio_sections,
)
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import Instrument, StockSplit, WorkspaceMarketPriceOverride
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.real_estate.withholding import effective_default_withholding_rate
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace, WorkspaceMembership

if TYPE_CHECKING:
    from django_stubs_ext import WithAnnotations


MARKET_CONFLICT = "conflicting_market_settings"


def _export_sections(current_workspace: Workspace) -> list[dict[str, Any]]:
    sections = section_rows_queryset(current_workspace, include_archived=True).order_by(
        "sort_order", "created_at", "name"
    )
    return [section_row(section) for section in sections]


def _export_preferences(user: User, current_workspace: Workspace) -> dict[str, Any]:
    overview = effective_overview_sections(user, current_workspace)
    portfolio = effective_portfolio_sections(user, current_workspace)
    return {
        "overview": {
            "included_section_ids": [str(pk) for pk in overview.included_section_ids],
            "include_manual_assets": overview.include_manual_assets,
            "scope": overview.source,
        },
        "portfolio": {
            "included_section_ids": [str(pk) for pk in portfolio.included_section_ids],
            "include_manual_assets": portfolio.include_manual_assets,
            "scope": portfolio.source,
        },
    }


def _visible_accounts_with_section(
    current_workspace: Workspace,
) -> QuerySet[WithAnnotations[Account, SectionPlacement]]:
    share_section = AssetShare.objects.filter(
        target=current_workspace,
        account_id=OuterRef("pk"),
    ).values("target_section_id")[:1]
    return cast(
        "QuerySet[WithAnnotations[Account, SectionPlacement]]",
        visible_accounts_for_workspace(current_workspace)
        .annotate(
            visible_section_id=Case(
                When(workspace=current_workspace, then=F("section_id")),
                default=Subquery(share_section),
                output_field=UUIDField(),
            )
        )
        .select_related("provider", "workspace")
        .order_by("name", "id"),
    )


def _export_account_row(account: WithAnnotations[Account, SectionPlacement]) -> dict[str, Any]:
    return {
        "id": str(account.id),
        "section_id": (
            str(account.visible_section_id) if account.visible_section_id is not None else None
        ),
        "name": account.name,
        "tracking_mode": account.tracking_mode,
        "subtype": account.subtype,
        "platform": provider_name(account),
        "importer_slug": account.importer_slug,
        "currency": account.currency,
        "archived_at": account.archived_at.isoformat() if account.archived_at else None,
        "workspace_id": str(account.workspace_id),
    }


def _export_account_snapshots(
    accounts: list[WithAnnotations[Account, SectionPlacement]], fx: ReportFx
) -> list[dict[str, Any]]:
    snapshots = (
        AccountSnapshot.objects.filter(account__in=accounts)
        .select_related("account__workspace")
        .order_by("date", "account_id", "id")
    )
    fx.prefetch(
        (item.account.workspace, item.currency or item.account.currency, item.date)
        for item in snapshots
        if None in (item.base_value, item.base_contribution, item.base_earnings)
    )
    rows: list[dict[str, Any]] = []
    for item in snapshots:
        base = snapshot_base_amounts(item, fx)
        rows.append(
            {
                "id": str(item.pk),
                "account_id": str(item.account_id),
                "date": item.date.isoformat(),
                "value": format(item.value, ".8f"),
                "contribution": format(item.contribution, ".8f"),
                "earnings": format(item.earnings, ".8f"),
                "currency": item.currency,
                "base_currency": item.base_currency,
                "base_value": number(base.value) if base.value is not None else None,
                "base_contribution": (
                    number(base.contribution) if base.contribution is not None else None
                ),
                "base_earnings": number(base.earnings) if base.earnings is not None else None,
                "fx_rate_to_base": (
                    number(item.fx_rate_to_base) if item.fx_rate_to_base is not None else None
                ),
                "fx_rate_date": item.fx_rate_date.isoformat() if item.fx_rate_date else None,
                "fx_source": item.fx_source,
            }
        )
    return rows


def _visible_instruments(
    current_workspace: Workspace, accounts: QuerySet[Account]
) -> list[Instrument]:
    return list(
        Instrument.objects.filter(kind__in=Instrument.Kind.values)
        .filter(
            Q(transactions__account__in=accounts) | Q(workspace_links__workspace=current_workspace)
        )
        .prefetch_related("identifiers")
        .order_by("name", "id")
        .distinct()
    )


def _export_transactions(
    accounts: QuerySet[Account], section_by_account: dict[UUID, str | None]
) -> list[dict[str, Any]]:
    items = (
        Transaction.objects.filter(
            account__in=accounts,
            instrument__kind__in=Instrument.Kind.values,
        )
        .select_related("account", "instrument")
        .order_by("trade_date", "created_at", "id")
    )
    return [
        {
            "id": str(item.id),
            "account_id": str(item.account_id),
            "section_id": section_by_account.get(item.account_id),
            "instrument_id": str(item.instrument_id),
            "instrument_kind": item.instrument.kind,
            "trade_date": item.trade_date.isoformat(),
            "settlement_date": item.settlement_date.isoformat() if item.settlement_date else None,
            "operation_type": item.operation_type,
            "cash_flow_type": item.cash_flow_type,
            "quantity": number(item.quantity),
            "quantity_exact": format(item.quantity, "f"),
            "unit_price": number(item.unit_price) if item.unit_price is not None else None,
            "fee": number(item.fee),
            "net_amount": number(item.net_amount),
            "currency": item.currency,
            "base_currency": item.base_currency,
            "base_unit_price": (
                number(item.base_unit_price) if item.base_unit_price is not None else None
            ),
            "base_net_amount": (
                number(item.base_net_amount) if item.base_net_amount is not None else None
            ),
            "base_fee": number(item.base_fee) if item.base_fee is not None else None,
            "fx_rate_to_base": (
                number(item.fx_rate_to_base) if item.fx_rate_to_base is not None else None
            ),
            "fx_rate_date": item.fx_rate_date.isoformat() if item.fx_rate_date else None,
            "fx_source": item.fx_source,
            "market": item.market,
            "provider_operation_type": item.provider_operation_type,
            "is_saveback": item.is_saveback,
        }
        for item in items
    ]


def _export_market_prices(
    current_workspace: Workspace,
    scopes: dict[UUID, Workspace],
    conflicts: dict[UUID, list[Workspace]],
    fx: ReportFx,
) -> list[dict[str, Any]]:
    prices = {price.pk: price for price in selected_prices_in_scopes(scopes)}
    if conflicts:
        conflict_overrides = scoped_market_rows(
            WorkspaceMarketPriceOverride, {}, conflicting_owners=conflicts
        ).select_related("instrument")
        prices.update((price.pk, price) for price in conflict_overrides)
    selected_prices = sorted(
        prices.values(),
        key=lambda item: (item.instrument.kind, item.instrument.name, item.instrument_id, item.pk),
    )
    base_currency = normalize_currency(current_workspace.base_currency)
    rows: list[dict[str, Any]] = []
    for price in selected_prices:
        market_error = MARKET_CONFLICT if price.instrument_id in conflicts else None
        row = {
            "id": str(price.pk),
            "instrument_id": str(price.instrument_id),
            "instrument_kind": price.instrument.kind,
            "workspace_id": (
                str(price.workspace_id) if isinstance(price, WorkspaceMarketPriceOverride) else None
            ),
            "quoted_at": price.quoted_at.isoformat(),
            "close": number(price.close),
            "currency": price.currency,
            "base_close": None,
            "base_currency": base_currency,
            "fx_rate_to_base": None,
            "fx_rate_date": None,
            "fx_source": "",
            "source": price.source,
            "fx_error": None,
            "market_error": market_error,
        }
        if market_error is None:
            try:
                conversion = fx.conversion(
                    scopes[price.instrument_id], price.currency, price.quoted_at.date()
                )
            except CurrencyConversionError as exc:
                row["fx_error"] = str(exc)
            else:
                row.update(
                    price_row(
                        price,
                        converted_price=price.close * conversion.rate,
                        base_currency=base_currency,
                        fx_rate=conversion.rate,
                        fx_rate_date=conversion.rate_date,
                        fx_source=conversion.source,
                    )
                )
        rows.append(row)
    return rows


def _export_stock_splits(
    scopes: dict[UUID, Workspace], conflicts: dict[UUID, list[Workspace]]
) -> list[dict[str, Any]]:
    splits = (
        scoped_market_rows(StockSplit, scopes, conflicting_owners=conflicts)
        .filter(instrument__kind__in=(Instrument.Kind.STOCK, Instrument.Kind.ETF))
        .order_by("-effective_date", "instrument_id", "id")
    )
    return [
        {
            **_stock_split_row(split),
            "workspace_id": str(split.workspace_id),
            "market_error": MARKET_CONFLICT if split.instrument_id in conflicts else None,
        }
        for split in splits
    ]


def _export_cashflow_projects(current_workspace: Workspace) -> list[dict[str, Any]]:
    share_section = AssetShare.objects.filter(
        target=current_workspace,
        real_estate_id=OuterRef("pk"),
    ).values("target_section_id")[:1]
    projects = cast(
        "QuerySet[WithAnnotations[RealEstateInvestment, SectionPlacement]]",
        visible_resources_for_workspace(current_workspace, RealEstateInvestment)
        .annotate(
            visible_section_id=Case(
                When(workspace=current_workspace, then=F("section_id")),
                default=Subquery(share_section),
                output_field=UUIDField(),
            )
        )
        .select_related("provider", "section")
        .prefetch_related("cash_flows")
        .order_by("-start_date", "name", "id"),
    )
    default_tax_rate = InstallationSettings.load().default_crowdfunding_tax_rate
    rows: list[dict[str, Any]] = []
    for item in projects:
        flows = sorted(
            item.cash_flows.all(),
            key=lambda flow: (flow.effective_date or date.min, flow.created_at),
        )
        rows.append(
            {
                **real_estate_row(item, default_tax_rate=default_tax_rate),
                "section_id": (
                    str(item.visible_section_id) if item.visible_section_id is not None else None
                ),
                "workspace_id": str(item.workspace_id),
                "archived_at": item.archived_at.isoformat() if item.archived_at else None,
                "effective_default_tax_rate": number(
                    effective_default_withholding_rate(item, default_tax_rate)
                ),
                "cash_flows": [
                    {
                        "id": str(flow.id),
                        "flow_type": flow.flow_type,
                        "effective_date": (
                            flow.effective_date.isoformat() if flow.effective_date else None
                        ),
                        "amount": number(flow.amount),
                        "withholding_rate": (
                            number(flow.withholding_rate)
                            if flow.withholding_rate is not None
                            else None
                        ),
                        "is_external": flow.is_external,
                        "source_note": flow.source_note,
                    }
                    for flow in flows
                ],
            }
        )
    return rows


def _export_manual_assets(request: Request) -> list[dict[str, Any]]:
    assets = visible_resources(request, ManualAsset).select_related("provider")
    return [
        {
            **manual_asset_row(asset),
            "valued_at": asset.valued_at.isoformat(),
            "archived_at": asset.archived_at.isoformat() if asset.archived_at else None,
        }
        for asset in assets.order_by("name", "id")
    ]


def export_payload(request: Request) -> dict[str, object]:
    user = cast(User, request.user)
    current_workspace = workspace(request)
    accounts_qs = visible_accounts_for_workspace(current_workspace)
    annotated_accounts = list(_visible_accounts_with_section(current_workspace))
    section_by_account = {
        account.pk: (
            str(account.visible_section_id) if account.visible_section_id is not None else None
        )
        for account in annotated_accounts
    }
    instruments = _visible_instruments(current_workspace, accounts_qs)
    scopes, conflicts = export_market_scopes(
        current_workspace, (item.pk for item in instruments), accounts_qs
    )
    fx = ReportFx()
    snapshots = _export_account_snapshots(annotated_accounts, fx)
    return {
        "format": "finanzr-workspace-v5",
        "workspace": user_payload(user, request),
        "summary": overview_calculation(current_workspace, user, fx=fx)[0],
        "sections": _export_sections(current_workspace),
        "preferences": _export_preferences(user, current_workspace),
        "accounts": [_export_account_row(account) for account in annotated_accounts],
        "account_snapshots": snapshots,
        "instruments": [
            {
                **instrument_row(item),
                "market_error": MARKET_CONFLICT if item.pk in conflicts else None,
            }
            for item in instruments
        ],
        "transactions": _export_transactions(accounts_qs, section_by_account),
        "market_prices": _export_market_prices(current_workspace, scopes, conflicts, fx),
        "stock_splits": _export_stock_splits(scopes, conflicts),
        "cashflow_projects": _export_cashflow_projects(current_workspace),
        "manual_assets": _export_manual_assets(request),
        "budget": budget_rows(request),
    }


@api_view(["GET"])
def export_account(request: Request) -> Response:
    return Response(
        export_payload(request),
        headers={"Content-Disposition": 'attachment; filename="finanzr-export.json"'},
    )


@api_view(["DELETE"])
def delete_account(request: Request) -> Response:
    user = cast(User, request.user)
    if not user.check_password(str(payload(request).get("password", ""))):
        return Response({"error": _("Incorrect password")}, status=400)
    memberships = list(WorkspaceMembership.objects.filter(user=user))
    if any(
        item.role == WorkspaceMembership.Role.OWNER
        and item.workspace.memberships.exclude(user=user).exists()
        for item in memberships
    ):
        return Response(
            {"error": _("Transfer ownership of your workspaces before deleting the account")},
            status=409,
        )
    with transaction.atomic():
        for item in memberships:
            if item.role == WorkspaceMembership.Role.OWNER:
                item.workspace.archived_at = timezone.now()
                item.workspace.save(update_fields=("archived_at",))
        user.delete()
    return Response(status=204)


@api_view(["GET"])
def audit_events(request: Request) -> Response:
    membership = active_membership(request)
    if membership.role != WorkspaceMembership.Role.OWNER:
        return Response({"error": _("Insufficient permissions")}, status=403)
    events = AuditEvent.objects.filter(workspace=membership.workspace)[:200]
    return Response(
        [
            {
                "event_type": event.event_type,
                "object_type": event.object_type,
                "status": event.metadata.get("status"),
                "created_at": event.created_at,
            }
            for event in events
        ]
    )
