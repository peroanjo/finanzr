import pytest
from apps.users.models import User
from django.test import Client
from django.urls import reverse
from rest_framework.test import APIClient

RETIRED_RESOURCE_ID = "00000000-0000-4000-8000-000000000001"


@pytest.mark.django_db
def test_health_check_includes_database_status(client: Client) -> None:
    response = client.get(reverse("health-check"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.django_db
def test_openapi_schema_is_available(client: Client) -> None:
    response = client.get(reverse("api-schema"))

    assert response.status_code == 200
    assert "application/vnd.oai.openapi" in response["Content-Type"]
    assert b"/api/health/" in response.content


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", f"/api/account-imports/funds/{RETIRED_RESOURCE_ID}"),
        ("post", f"/api/account-imports/stocks/{RETIRED_RESOURCE_ID}"),
        ("post", f"/api/account-imports/crypto/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/savings/accounts"),
        ("get", f"/api/savings/accounts/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/savings/history"),
        ("get", f"/api/savings/history/{RETIRED_RESOURCE_ID}/2026-01-31"),
        ("get", "/api/investments/accounts"),
        ("get", f"/api/investments/accounts/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/investments/history"),
        ("get", f"/api/investments/history/{RETIRED_RESOURCE_ID}/2026-01-31"),
        ("get", "/api/real-estate"),
        ("get", f"/api/real-estate/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/fund-accounts"),
        ("get", f"/api/fund-accounts/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/stock-accounts"),
        ("get", f"/api/stock-accounts/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/crypto-accounts"),
        ("get", f"/api/crypto-accounts/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/funds"),
        ("get", f"/api/funds/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/stocks"),
        ("get", f"/api/stocks/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/cryptos"),
        ("get", f"/api/cryptos/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/orders"),
        ("get", f"/api/orders/{RETIRED_RESOURCE_ID}"),
        ("post", "/api/fund-orders/upload"),
        ("post", "/api/fund-prices/fetch"),
        ("get", "/api/stock-orders"),
        ("post", "/api/stock-orders/upload-tr"),
        ("get", f"/api/stock-orders/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/crypto-orders"),
        ("post", "/api/crypto-orders/upload-kraken-pro"),
        ("get", f"/api/crypto-orders/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/fund-prices"),
        ("get", f"/api/fund-prices/{RETIRED_RESOURCE_ID}"),
        ("post", "/api/stock-prices/fetch"),
        ("get", "/api/stock-prices"),
        ("get", f"/api/stock-prices/{RETIRED_RESOURCE_ID}"),
        ("post", "/api/crypto-prices/fetch"),
        ("get", "/api/crypto-prices"),
        ("get", "/api/fund-analysis"),
        ("get", "/api/stock-analysis"),
        ("get", "/api/crypto-analysis"),
        ("get", "/api/stock-splits"),
        ("get", f"/api/stock-splits/{RETIRED_RESOURCE_ID}"),
        ("get", f"/api/fund-chart/{RETIRED_RESOURCE_ID}"),
        ("get", f"/api/stock-chart/{RETIRED_RESOURCE_ID}"),
        ("get", f"/api/crypto-chart/{RETIRED_RESOURCE_ID}"),
        ("get", "/api/investment-performance/fund"),
        ("get", "/api/investment-performance/stock"),
        ("get", "/api/investment-performance/crypto"),
        ("post", "/api/crypto-orders/upload-kraken"),
    ],
)
def test_retired_legacy_fixed_category_routes_return_404(
    api_session: tuple[APIClient, User], method: str, path: str
) -> None:
    client, _ = api_session
    response = getattr(client, method)(path)

    assert response.status_code == 404


@pytest.mark.django_db
def test_admin_requires_authentication(client: Client) -> None:
    response = client.get(reverse("admin:index"))

    assert response.status_code == 302
    assert reverse("admin:login") in response["Location"]
