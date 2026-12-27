from __future__ import annotations

from django.db.models import QuerySet
from rest_framework.request import Request

from apps.accounts.models import Account, FinancialProvider
from apps.api.context import workspace
from apps.api.sharing import visible_accounts_for_workspace
from apps.workspaces.models import Workspace


def kind_accounts(request: Request, kind: str) -> QuerySet[Account]:
    return kind_accounts_for_workspace(workspace(request), kind)


def kind_accounts_for_workspace(current_workspace: Workspace, kind: str) -> QuerySet[Account]:
    return visible_accounts_for_workspace(current_workspace).filter(
        kind=kind, archived_at__isnull=True
    )


def resolve_provider(label: str) -> tuple[FinancialProvider | None, str]:
    value = label.strip()
    provider = FinancialProvider.objects.filter(name__iexact=value).first() if value else None
    return provider, "" if provider else value
