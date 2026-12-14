"""Regression test for constant SQL cost when Account.provider is populated."""

import copy
import uuid
from typing import Any

import pytest
from apps.accounts.models import Account, FinancialProvider
from apps.common.models import SummaryPreference
from apps.transactions.models import Transaction
from apps.users.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

PROVIDERS = (
    ("fund", Account.Kind.FUNDS, "Canonical Fund Bank"),
    ("stock", Account.Kind.STOCKS, "Canonical Stock Broker"),
    ("crypto", Account.Kind.CRYPTO, "Canonical Crypto Exchange"),
)


def _clone(seed: Transaction, index: int) -> Transaction:
    row = copy.copy(seed)
    row.id, row.external_id = uuid.uuid4(), f"{seed.external_id}-copy-{index}"
    return row


def _measure(client: APIClient) -> tuple[dict[str, Any], dict[str, int]]:
    payloads: dict[str, Any] = {}
    counts: dict[str, int] = {}
    for url in ("/api/overview", "/api/portfolio-analysis", "/api/stock-orders"):
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url)
        assert response.status_code == 200 and captured
        payloads[url], counts[url] = response.json(), len(captured)
    return payloads, counts


@pytest.mark.django_db
def test_provider_queries_stay_constant(traded_context: tuple[APIClient, User]) -> None:
    """Real Account.provider rows keep SQL constant as transactions scale 12 -> 120."""
    client, user = traded_context
    workspace = user.memberships.get().workspace
    SummaryPreference.objects.create(
        user=user, workspace=workspace, included_sources=["funds", "stocks", "crypto"]
    )
    for origin, kind, name in PROVIDERS:
        account = Account.objects.get(workspace=workspace, kind=kind)
        assert account.provider_label and account.provider_label != name
        account.provider = FinancialProvider.objects.create(
            slug=f"synth-{origin}-provider",
            name=name,
            provider_type=FinancialProvider.ProviderType.BROKER,
        )
        account.save(update_fields=["provider"])

    seeds = list(Transaction.objects.order_by("external_id"))
    Transaction.objects.bulk_create(_clone(s, i) for i in range(1, 4) for s in seeds)
    assert Transaction.objects.count() == 12
    base, base_sql = _measure(client)

    Transaction.objects.bulk_create(_clone(s, i) for i in range(4, 40) for s in seeds)
    assert Transaction.objects.count() == 120
    scaled, scaled_sql = _measure(client)

    assert scaled_sql == base_sql
    assert len(base["/api/stock-orders"]) == 4 and len(scaled["/api/stock-orders"]) == 40
    assert scaled["/api/portfolio-analysis"]["total"] > base["/api/portfolio-analysis"]["total"]
    expected = {origin: name for origin, _, name in PROVIDERS}
    for data in (base, scaled):
        overview, portfolio = data["/api/overview"], data["/api/portfolio-analysis"]
        assert overview["summary"]["net_worth"] == pytest.approx(portfolio["total"])
        assert {item["origen"]: item["plataforma"] for item in portfolio["items"]} == expected
