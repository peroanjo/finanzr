"""Project and cash-flow operations for workspace cash-flow sections."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.db.models import QuerySet, prefetch_related_objects
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.api.context import workspace
from apps.api.permissions import forbidden_if_readonly
from apps.api.real_estate_projection import section_project_rows
from apps.api.request_data import decimal
from apps.api.schemas import sections as schemas
from apps.api.section_account_access import SectionWriteConflict, lock_section_for_write
from apps.api.sharing import require_resource_write, visible_section_real_estate
from apps.market_data.fx import normalize_currency
from apps.real_estate.models import RealEstateCashFlow, RealEstateInvestment
from apps.real_estate.withholding import effective_withholding_rate
from apps.workspaces.models import WorkspaceSection
from apps.workspaces.section_templates import SectionEngine

CAPITAL_FLOW_TYPES = (
    RealEstateCashFlow.FlowType.CONTRIBUTION,
    RealEstateCashFlow.FlowType.REINVESTMENT,
)
MOVEMENT_FLOW_TYPES = (
    RealEstateCashFlow.FlowType.CAPITAL_RETURN,
    RealEstateCashFlow.FlowType.PROFIT,
)


def _section(request: Request, section_id: UUID) -> WorkspaceSection:
    section = get_object_or_404(workspace(request).sections, pk=section_id)
    if section.engine != SectionEngine.CASHFLOW_PROJECTS:
        raise ValidationError({"error": _("The section does not track cash-flow projects")})
    return section


def _projects(section: WorkspaceSection) -> QuerySet[RealEstateInvestment]:
    return visible_section_real_estate(section.workspace, section).filter(archived_at__isnull=True)


def _lock_write_project(
    request: Request,
    section: WorkspaceSection,
    project_id: UUID,
    *,
    delete_resource: bool = False,
) -> tuple[WorkspaceSection, RealEstateInvestment]:
    # Resolve placement again after locking workspaces, in case a share or project moved.
    owner_id = (
        _projects(section).filter(pk=project_id).values_list("workspace_id", flat=True).first()
    )
    owner_ids = (owner_id,) if owner_id is not None else ()
    section = lock_section_for_write(section, *owner_ids)
    if owner_id is None:
        raise Http404
    item = (
        _projects(section)
        .filter(pk=project_id)
        .select_related("workspace", "provider", "section")
        .order_by("pk")
        .select_for_update(of=("self",))
        .first()
    )
    if item is None or item.workspace_id != owner_id:
        raise Http404
    require_resource_write(request, item, delete_resource=delete_resource)
    if item.section and item.section.archived_at is not None:
        raise SectionWriteConflict(_("The project's owning section is archived"))
    return section, item


def _update_project_metadata(item: RealEstateInvestment, data: dict[str, Any]) -> list[str]:
    fields: list[str] = []
    if "name" in data:
        item.name = str(data["name"]).strip()
        fields.append("name")
    if "platform" in data:
        item.provider = None
        item.provider_label = str(data["platform"]).strip()
        fields.extend(("provider", "provider_label"))
    if "status" in data:
        item.status = str(data["status"])
        fields.append("status")
    if "start_date" in data:
        item.start_date = data["start_date"]
        fields.append("start_date")
    if "maturity_date" in data:
        item.maturity_date = data["maturity_date"]
        fields.append("maturity_date")
    if "expected_profit" in data:
        item.expected_profit = data["expected_profit"]
        fields.append("expected_profit")
    if "expected_irr_percent" in data:
        item.expected_irr = decimal(data["expected_irr_percent"]) / Decimal("100")
        fields.append("expected_irr")
    if "expected_term_months" in data:
        item.expected_term_months = int(data["expected_term_months"] or 0) or None
        fields.append("expected_term_months")
    if "origin" in data:
        item.origin = str(data["origin"])
        fields.append("origin")
    if "tax_rate" in data:
        item.tax_rate = data["tax_rate"]
        fields.append("tax_rate")
    return fields


def _replace_capital_flows(item: RealEstateInvestment, data: dict[str, Any]) -> None:
    existing = list(item.cash_flows.filter(flow_type__in=CAPITAL_FLOW_TYPES))
    existing_contribution = sum(
        (
            flow.amount
            for flow in existing
            if flow.flow_type == RealEstateCashFlow.FlowType.CONTRIBUTION
        ),
        Decimal("0"),
    )
    existing_reinvestment = sum(
        (
            flow.amount
            for flow in existing
            if flow.flow_type == RealEstateCashFlow.FlowType.REINVESTMENT
        ),
        Decimal("0"),
    )
    initial = (
        decimal(data["initial_capital"])
        if "initial_capital" in data
        else existing_contribution + existing_reinvestment
    )
    new = (
        decimal(data["new_capital"])
        if "new_capital" in data
        else (initial if "initial_capital" in data else existing_contribution)
    )
    if new > initial:
        raise ValidationError({"new_capital": _("New capital cannot exceed initial capital")})
    item.cash_flows.filter(flow_type__in=CAPITAL_FLOW_TYPES).delete()
    for flow_type, amount, external in (
        (RealEstateCashFlow.FlowType.CONTRIBUTION, new, True),
        (RealEstateCashFlow.FlowType.REINVESTMENT, max(Decimal("0"), initial - new), False),
    ):
        if amount > 0:
            RealEstateCashFlow.objects.create(
                investment=item,
                flow_type=flow_type,
                amount=amount,
                effective_date=item.start_date,
                is_external=external,
            )


def _replace_movements(item: RealEstateInvestment, movements: list[dict[str, Any]]) -> None:
    existing_flows = {
        str(flow.id): flow for flow in item.cash_flows.filter(flow_type__in=MOVEMENT_FLOW_TYPES)
    }
    allowed_types = set(MOVEMENT_FLOW_TYPES)
    default_rate: Decimal | None = None
    new_flows: list[RealEstateCashFlow] = []
    for movement in movements:
        flow_type = str(movement.get("flow_type", ""))
        if flow_type not in allowed_types:
            raise ValidationError({"error": _("An invalid cash-flow movement type was received")})
        if (
            flow_type != RealEstateCashFlow.FlowType.PROFIT
            and movement.get("withholding_rate") is not None
        ):
            raise ValidationError({"error": _("Withholding rate only applies to profit movements")})
        amount = decimal(movement.get("amount"))
        if amount <= 0:
            continue
        flow_date: date | None = (
            movement.get("effective_date")
            if isinstance(movement.get("effective_date"), date)
            else None
        )
        existing_flow = existing_flows.get(str(movement.get("id") or ""))
        if flow_type == RealEstateCashFlow.FlowType.PROFIT:
            if "withholding_rate" in movement and movement["withholding_rate"] is not None:
                withholding_rate: Decimal | None = decimal(movement["withholding_rate"])
            elif (
                "withholding_rate" not in movement
                and existing_flow is not None
                and existing_flow.flow_type == RealEstateCashFlow.FlowType.PROFIT
                and existing_flow.withholding_rate is not None
            ):
                withholding_rate = existing_flow.withholding_rate
            else:
                if default_rate is None:
                    default_rate = effective_withholding_rate(item)
                withholding_rate = default_rate
        else:
            withholding_rate = None
        new_flows.append(
            RealEstateCashFlow(
                investment=item,
                flow_type=flow_type,
                amount=amount,
                effective_date=flow_date,
                withholding_rate=withholding_rate,
                is_external=False,
                source_note=str(movement.get("note", ""))[:240],
            )
        )
    item.cash_flows.filter(flow_type__in=MOVEMENT_FLOW_TYPES).delete()
    if new_flows:
        RealEstateCashFlow.objects.bulk_create(new_flows)


def _project_row(
    request: Request, section: WorkspaceSection, item: RealEstateInvestment
) -> dict[str, Any]:
    prefetch_related_objects([item], "cash_flows")
    return section_project_rows(request, section, [item])[0]


@api_view(["GET", "POST"])
@transaction.atomic
def section_cashflow_projects(request: Request, section_id: UUID) -> Response:
    section = _section(request, section_id)
    if request.method == "GET":
        items = list(
            _projects(section)
            .select_related("workspace", "provider", "section")
            .prefetch_related("cash_flows")
            .order_by("-start_date", "name", "id")
        )
        return Response(section_project_rows(request, section, items))

    section = lock_section_for_write(section)
    if denied := forbidden_if_readonly(request):
        return denied
    serializer = schemas.CashflowProjectCreateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    data = serializer.validated_data
    item = RealEstateInvestment(
        workspace=section.workspace,
        section=section,
        currency=normalize_currency(section.workspace.base_currency),
    )
    _update_project_metadata(item, data)
    try:
        item.save()
    except ModelValidationError as exc:
        raise ValidationError({"error": exc.messages[0]}) from exc
    _replace_capital_flows(item, data)
    if "movements" in data:
        _replace_movements(item, data["movements"])
    return Response(_project_row(request, section, item), status=201)


@api_view(["GET", "PATCH", "DELETE"])
@transaction.atomic
def section_cashflow_project(request: Request, section_id: UUID, project_id: UUID) -> Response:
    section = _section(request, section_id)
    if request.method == "GET":
        item = get_object_or_404(
            _projects(section)
            .select_related("workspace", "provider", "section")
            .prefetch_related("cash_flows"),
            pk=project_id,
        )
        return Response(section_project_rows(request, section, [item])[0])

    section, item = _lock_write_project(
        request, section, project_id, delete_resource=request.method == "DELETE"
    )
    if request.method == "DELETE":
        item.cash_flows.all().delete()
        item.delete()
        return Response({"ok": True})

    serializer = schemas.CashflowProjectUpdateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    data = serializer.validated_data
    fields = _update_project_metadata(item, data)
    if fields:
        try:
            item.save(update_fields=[*fields, "updated_at"])
        except ModelValidationError as exc:
            raise ValidationError({"error": exc.messages[0]}) from exc
    if any(key in data for key in ("initial_capital", "new_capital", "start_date")):
        _replace_capital_flows(item, data)
    if "movements" in data:
        _replace_movements(item, data["movements"])
    return Response(_project_row(request, section, item))
