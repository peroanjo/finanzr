from __future__ import annotations

from uuid import UUID

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from rest_framework.request import Request

from apps.accounts.models import Account, FinancialProvider
from apps.api.context import workspace
from apps.api.sharing import require_resource_write, visible_accounts_for_workspace
from apps.workspaces.models import Workspace


def kind_accounts(request: Request, kind: str) -> QuerySet[Account]:
    return kind_accounts_for_workspace(workspace(request), kind)


def kind_accounts_for_workspace(current_workspace: Workspace, kind: str) -> QuerySet[Account]:
    return visible_accounts_for_workspace(current_workspace).filter(
        kind=kind, archived_at__isnull=True
    )


def find_traded_account(
    request: Request, kind: str, account_id: UUID, *, require_write: bool | None = None
) -> Account:
    """Resolve a traded account by its native UUID within the active workspace."""

    item = get_object_or_404(kind_accounts(request, kind), pk=account_id)
    if require_write is None:
        require_write = request.method not in {"GET", "HEAD", "OPTIONS"}
    if require_write:
        require_resource_write(request, item)
    return item


def find_savings_account(
    request: Request, account_id: UUID, *, require_write: bool | None = None
) -> Account:
    return find_traded_account(
        request, Account.Kind.SAVINGS, account_id, require_write=require_write
    )


def find_manual_investment_account(
    request: Request, account_id: UUID, *, require_write: bool | None = None
) -> Account:
    return find_traded_account(
        request, Account.Kind.MANUAL_INVESTMENT, account_id, require_write=require_write
    )


def resolve_provider(label: str) -> tuple[FinancialProvider | None, str]:
    value = label.strip()
    provider = FinancialProvider.objects.filter(name__iexact=value).first() if value else None
    return provider, "" if provider else value
