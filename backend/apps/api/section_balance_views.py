"""Account metadata and monthly balances for a workspace balance section."""

from calendar import monthrange
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account, AccountSnapshot
from apps.accounts.services import save_section_snapshot
from apps.api.context import workspace
from apps.api.permissions import forbidden_if_readonly
from apps.api.projection import number
from apps.api.report_fx import ReportFx
from apps.api.schemas import sections as schemas
from apps.api.section_account_access import (
    lock_section_accounts_for_write,
    lock_section_for_write,
    section_account_rows,
    update_account_metadata,
)
from apps.api.section_queries import SnapshotAmounts, snapshot_base_amounts
from apps.api.sharing import visible_section_accounts
from apps.market_data.fx import CurrencyConversionError
from apps.workspaces.models import WorkspaceSection
from apps.workspaces.section_templates import PatrimonyBucket, SectionEngine


class BalanceSectionConflict(APIException):
    status_code = 409
    default_code = "balance_section_conflict"


def _section(request: Request, section_id: UUID) -> WorkspaceSection:
    section = get_object_or_404(workspace(request).sections, pk=section_id)
    if section.engine != SectionEngine.BALANCE_ACCOUNTS:
        raise ValidationError({"error": _("The section does not track balance accounts")})
    return section


def _accounts(section: WorkspaceSection) -> QuerySet[Account]:
    return visible_section_accounts(section.workspace, section).filter(
        tracking_mode=Account.TrackingMode.BALANCE, archived_at__isnull=True
    )


def _lock_write_account(
    request: Request, section: WorkspaceSection, account_id: UUID, *, delete_resource: bool = False
) -> tuple[WorkspaceSection, Account]:
    section, accounts = lock_section_accounts_for_write(
        request, section, _accounts, account_id, delete_resource=delete_resource
    )
    return section, accounts[account_id]


def _allows_contributions(section: WorkspaceSection, account: Account) -> bool:
    return bool(
        section.config.get("allow_contributions", True)
        and (account.section is None or account.section.config.get("allow_contributions", True))
    )


def _account_rows(
    request: Request, section: WorkspaceSection, accounts: list[Account]
) -> list[dict[str, Any]]:
    return section_account_rows(
        request,
        section,
        accounts,
        lambda item: {"allow_contributions": _allows_contributions(section, item)},
    )


def _snapshot_row(item: AccountSnapshot, fx: ReportFx | None = None) -> dict[str, Any]:
    base = (
        snapshot_base_amounts(item, fx)
        if fx is not None
        else SnapshotAmounts(item.base_value, item.base_contribution, item.base_earnings)
    )
    return {
        "id": str(item.pk),
        "account_id": str(item.account_id),
        "date": item.date.isoformat(),
        "value": format(item.value, ".8f"),
        "contribution": format(item.contribution, ".8f"),
        "earnings": format(item.earnings, ".8f"),
        "currency": item.currency,
        "base_currency": item.base_currency,
        "base_value": number(base.value) if base.value is not None else None,
        "base_contribution": number(base.contribution) if base.contribution is not None else None,
        "base_earnings": number(base.earnings) if base.earnings is not None else None,
        "fx_rate_to_base": (
            number(item.fx_rate_to_base) if item.fx_rate_to_base is not None else None
        ),
        "fx_rate_date": item.fx_rate_date.isoformat() if item.fx_rate_date else None,
        "fx_source": item.fx_source,
    }


def balance_accounts(request: Request, section: WorkspaceSection) -> Response:
    if request.method != "POST":
        accounts = _accounts(section).select_related("workspace", "provider", "section")
        return Response(_account_rows(request, section, list(accounts)))
    section = lock_section_for_write(section)
    if denied := forbidden_if_readonly(request):
        return denied
    data = request.data
    if isinstance(data, dict) and "subtype" not in data:
        data = data.copy()
        data["subtype"] = section.config.get("default_subtype", "")
    serializer = schemas.BalanceAccountCreateSerializer(data=data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    item = Account(
        workspace=section.workspace,
        section=section,
        tracking_mode=Account.TrackingMode.BALANCE,
        kind=(
            Account.Kind.SAVINGS
            if section.patrimony_bucket == PatrimonyBucket.LIQUID
            else Account.Kind.MANUAL_INVESTMENT
        ),
        currency=section.workspace.base_currency,
    )
    update_account_metadata(item, serializer.validated_data)
    item.save()
    return Response(_account_rows(request, section, [item])[0], status=201)


def balance_account(request: Request, section: WorkspaceSection, account_id: UUID) -> Response:
    section, item = _lock_write_account(
        request, section, account_id, delete_resource=request.method == "DELETE"
    )
    if request.method == "DELETE":
        item.transactions.all().delete()
        item.snapshots.all().delete()
        item.delete()
        return Response({"ok": True})

    serializer = schemas.BalanceAccountUpdateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    fields = update_account_metadata(item, serializer.validated_data)
    if fields:
        try:
            item.save(update_fields=[*fields, "updated_at"])
        except ModelValidationError as exc:
            raise ValidationError({"error": exc.messages[0]}) from exc
    return Response(_account_rows(request, section, [item])[0])


def _save_snapshot(
    section: WorkspaceSection,
    account: Account,
    data: dict[str, Any],
    original: AccountSnapshot | None = None,
) -> AccountSnapshot:
    if original is not None and not data:
        return original
    if "date" in data:
        day = data["date"]
        month_end = day.replace(day=monthrange(day.year, day.month)[1])
    else:
        assert original is not None
        month_end = original.date

    history = account.snapshots.all()
    if original is not None:
        history = history.exclude(pk=original.pk)
    duplicate = history.filter(date=month_end)
    if duplicate.exists():
        raise BalanceSectionConflict(
            _("A balance is already recorded for that month. Edit the existing close.")
        )

    if data.get("contribution") and not _allows_contributions(section, account):
        raise ValidationError(
            {"error": _("Contributions are disabled for this account in this section")}
        )
    try:
        return save_section_snapshot(
            account=account,
            snapshot_date=month_end,
            value=data["value"] if original is None else data.get("value", original.value),
            contribution=data.get(
                "contribution", original.contribution if original else Decimal(0)
            ),
            earnings=data.get("earnings", original.earnings if original else None),
            original=original,
        )
    except CurrencyConversionError as exc:
        raise ValidationError(
            {"error": _("Currency conversion is unavailable for this date")}
        ) from exc
    except ModelValidationError as exc:
        raise ValidationError(
            {"error": _("The balance or its conversion exceeds the supported range")}
        ) from exc
    except IntegrityError as exc:
        if duplicate.exists():
            raise BalanceSectionConflict(
                _("A balance is already recorded for that month. Edit the existing close.")
            ) from exc
        raise


@api_view(["GET", "POST"])
@transaction.atomic
def section_balance_history(request: Request, section_id: UUID) -> Response:
    section = _section(request, section_id)
    if request.method != "POST":
        if "cuenta_id" in request.query_params:
            raise ValidationError({"error": _("Use account_id for account filtering")})
        accounts = _accounts(section)
        account_filter = request.query_params.get("account_id")
        if account_filter:
            try:
                account_uuid = UUID(account_filter)
            except ValueError as exc:
                raise ValidationError({"error": _("A valid account ID was expected")}) from exc
            selected = get_object_or_404(accounts, pk=account_uuid)
            accounts = accounts.filter(pk=selected.pk)
        history = (
            AccountSnapshot.objects.filter(account__in=accounts)
            .select_related("account__workspace")
            .order_by("date", "account_id")
        )
        fx = ReportFx()
        return Response([_snapshot_row(item, fx) for item in history])

    serializer = schemas.BalanceSnapshotCreateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    data = serializer.validated_data
    section, account = _lock_write_account(request, section, data["account_id"])
    return Response(_snapshot_row(_save_snapshot(section, account, data)), status=201)


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def section_balance_snapshot(
    request: Request, section_id: UUID, account_id: UUID, value_date: str
) -> Response:
    section = _section(request, section_id)
    section, account = _lock_write_account(request, section, account_id)
    try:
        snapshot_date = date.fromisoformat(value_date)
    except ValueError as exc:
        raise ValidationError({"error": _("A valid date was expected")}) from exc
    if request.method == "DELETE":
        account.snapshots.filter(date=snapshot_date).delete()
        return Response({"ok": True})

    original = get_object_or_404(account.snapshots, date=snapshot_date)
    serializer = schemas.BalanceSnapshotUpdateSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": serializer.errors}, status=400)
    return Response(
        _snapshot_row(_save_snapshot(section, account, serializer.validated_data, original))
    )
