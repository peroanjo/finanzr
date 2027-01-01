from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from apps.accounts.models import Account
from apps.api import performance_views
from apps.market_data.fx import FxConversion
from apps.market_data.models import Instrument, InstrumentIdentifier, WorkspaceInstrument
from apps.planning.models import BudgetLine
from apps.portfolio.models import ManualAsset
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceMembership
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from tests.section_helpers import section_for, section_url


def workspace_client(slug: str, base_currency: str) -> tuple[Workspace, APIClient]:
    workspace = Workspace.objects.create(name=slug.title(), slug=slug, base_currency=base_currency)
    user = User.objects.create_user(email=f"{slug}@example.com", password="password123")
    WorkspaceMembership.objects.create(workspace=workspace, user=user, role="owner")
    client = APIClient()
    client.force_authenticate(user)
    session = client.session
    session["active_workspace_id"] = str(workspace.pk)
    session.save()
    return workspace, client


@pytest.mark.django_db
def test_session_exposes_each_workspace_reporting_currency() -> None:
    workspace, client = workspace_client("usd-session", "USD")

    response = client.get("/api/auth/me")

    assert response.status_code == 200
    assert response.json()["workspaces"] == [
        {
            "id": str(workspace.pk),
            "name": "Usd-Session",
            "slug": "usd-session",
            "is_personal": False,
            "is_shared": False,
            "base_currency": "USD",
            "role": "owner",
        }
    ]


@pytest.mark.django_db
def test_reporting_currency_change_is_blocked_after_financial_data_exists() -> None:
    workspace = Workspace.objects.create(name="Reporting", slug="reporting", base_currency="USD")
    workspace.base_currency = "GBP"
    workspace.save()
    ManualAsset.objects.create(
        workspace=workspace,
        name="Cash reserve",
        asset_class="Cash",
        value=Decimal("100"),
        currency="GBP",
        valued_at=date(2026, 8, 1),
    )

    workspace.base_currency = "EUR"
    with pytest.raises(ValidationError) as exc_info:
        workspace.save()

    assert "base_currency" in exc_info.value.message_dict
    workspace.refresh_from_db()
    assert workspace.base_currency == "GBP"


@pytest.mark.django_db
def test_implicit_amounts_are_labeled_with_the_workspace_currency() -> None:
    workspace, client = workspace_client("usd-amounts", "USD")
    projects_section = section_for(workspace, "real_estate_crowdfunding")

    portfolio = client.post(
        "/api/portfolio",
        {"name": "Emergency fund", "asset_class": "Cash", "value": 500},
        format="json",
    )
    budget = client.put(
        "/api/budget",
        [{"categoria": "Housing", "cantidad": 1200, "tipo": "expense"}],
        format="json",
    )
    real_estate = client.post(
        section_url(projects_section, "projects"),
        {
            "name": "Property note",
            "start_date": "2026-01-01",
            "initial_capital": 1000,
            "new_capital": 1000,
        },
        format="json",
    )

    assert portfolio.status_code == real_estate.status_code == 201
    assert budget.status_code == 200
    assert portfolio.json()["currency"] == "USD"
    assert budget.json()[0]["moneda"] == "USD"
    assert real_estate.json()["currency"] == "USD"
    assert ManualAsset.objects.get(workspace=workspace).currency == "USD"
    assert BudgetLine.objects.get(workspace=workspace).currency == "USD"
    assert RealEstateInvestment.objects.get(workspace=workspace).currency == "USD"


@pytest.mark.django_db
def test_fund_history_is_isolated_by_workspace_and_reporting_currency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eur_workspace, eur_client = workspace_client("eur-fund-cache", "EUR")
    usd_workspace, usd_client = workspace_client("usd-fund-cache", "USD")
    instrument = Instrument.objects.create(
        kind=Instrument.Kind.FUND,
        name="Synthetic Fund",
        quote_currency="USD",
    )
    InstrumentIdentifier.objects.create(
        instrument=instrument,
        scheme=InstrumentIdentifier.Scheme.ISIN,
        value="TEST",
        venue="",
        is_primary=True,
    )
    sections = []
    for ws, currency in ((eur_workspace, "EUR"), (usd_workspace, "USD")):
        sec = section_for(ws, "funds")
        sections.append(sec)
        WorkspaceInstrument.objects.create(workspace=ws, instrument=instrument)
        account = Account.objects.create(
            workspace=ws,
            section=sec,
            tracking_mode=Account.TrackingMode.TRADED,
            name="Synthetic fund account",
            kind=Account.Kind.FUNDS,
            currency=currency,
        )
        Transaction.objects.create(
            account=account,
            instrument=instrument,
            trade_date=date(2026, 1, 1),
            operation_type=Transaction.OperationType.BUY,
            cash_flow_type=Transaction.CashFlowType.CONTRIBUTION,
            quantity=Decimal("1"),
            unit_price=Decimal("100"),
            net_amount=Decimal("100"),
            fee=Decimal("0"),
            currency=currency,
            base_currency=currency,
            base_unit_price=Decimal("100"),
            base_net_amount=Decimal("100"),
            base_fee=Decimal("0"),
        )
    monkeypatch.setattr(performance_views, "yahoo_ticker", lambda *_args: "TEST")
    monkeypatch.setattr(
        performance_views,
        "yahoo_chart",
        lambda *_args, **_kwargs: (
            {"currency": "USD"},
            [{"fecha": "2026-01-02", "precio": 100}],
        ),
    )

    requested_bases: list[str] = []

    def rates(
        _quote: str, base: str, dates: list[date], **_kwargs: Any
    ) -> dict[date, FxConversion]:
        requested_bases.append(base)
        rate = Decimal("0.9") if base == "EUR" else Decimal("1")
        return {value: FxConversion(rate, value, "test") for value in dates}

    monkeypatch.setattr(performance_views, "rates_to_base", rates)

    eur = eur_client.get(section_url(sections[0], "performance?account_id=all&range=1y"))
    usd = usd_client.get(section_url(sections[1], "performance?account_id=all&range=1y"))

    assert eur.status_code == usd.status_code == 200
    assert eur.json()["data"][0]["value"] == 90
    assert usd.json()["data"][0]["value"] == 100
    assert requested_bases == ["EUR", "USD"]
