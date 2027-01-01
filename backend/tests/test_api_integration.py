import pytest
from apps.users.models import User
from apps.workspaces.section_services import backfill_workspace_sections
from django.db import transaction
from rest_framework.test import APIClient

from tests.section_helpers import section_url


@pytest.mark.django_db(transaction=True)
def test_read_endpoints_are_served_from_django_models(api_context: tuple[APIClient, User]) -> None:
    client, user = api_context
    workspace = user.memberships.get().workspace
    with transaction.atomic():
        backfill_workspace_sections(workspace)
    by_template = {section.template_key: section for section in workspace.sections.all()}
    savings = by_template["savings"]
    investments = by_template["investment_accounts"]
    funds = by_template["funds"]
    stocks = by_template["stocks_etfs"]
    crypto = by_template["crypto"]
    real_estate = by_template["real_estate_crowdfunding"]

    endpoints = {
        "/api/overview": dict,
        "/api/summary": dict,
        "/api/importers": list,
        "/api/net-worth-history": list,
        "/api/portfolio": list,
        "/api/portfolio-analysis": dict,
        "/api/budget": list,
        "/api/sections": list,
        "/api/section-templates": dict,
        section_url(savings, "accounts"): list,
        section_url(savings, "history"): list,
        section_url(investments, "accounts"): list,
        section_url(investments, "history"): list,
        section_url(real_estate, "projects"): list,
        section_url(funds, "accounts"): list,
        section_url(stocks, "accounts"): list,
        section_url(crypto, "accounts"): list,
        section_url(funds, "instruments"): list,
        section_url(stocks, "instruments"): list,
        section_url(crypto, "instruments"): list,
        section_url(funds, "transactions"): list,
        section_url(stocks, "transactions"): list,
        section_url(crypto, "transactions"): list,
        section_url(funds, "prices"): list,
        section_url(stocks, "prices"): list,
        section_url(crypto, "prices"): list,
        section_url(funds, "analysis"): dict,
        section_url(stocks, "analysis"): dict,
        section_url(crypto, "analysis"): dict,
        section_url(stocks, "splits"): list,
        section_url(funds, "importers"): list,
        section_url(stocks, "importers"): list,
        section_url(crypto, "importers"): list,
    }
    for endpoint, response_type in endpoints.items():
        response = client.get(endpoint)
        assert response.status_code == 200, (endpoint, response.content)
        assert isinstance(response.json(), response_type)


@pytest.mark.django_db(transaction=True)
def test_api_requires_authentication(api_session: tuple[APIClient, User]) -> None:
    anonymous = APIClient()
    assert anonymous.get("/api/summary").status_code in {401, 403}
