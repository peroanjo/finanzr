from decimal import Decimal
from io import StringIO
from uuid import UUID

import pytest
from apps.accounts.models import Account
from apps.audit.models import AuditEvent
from apps.common.management.commands.seed_demo_data import DEMO_PASSWORD
from apps.common.models import PortfolioPreference, SummaryPreference
from apps.imports.models import ImportBatch
from apps.market_data.models import Instrument, MarketPrice, WorkspaceMarketPriceOverride
from apps.real_estate.models import RealEstateInvestment
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import Workspace, WorkspaceSection
from django.core.management import call_command
from rest_framework.test import APIClient


@pytest.mark.django_db(transaction=True)
def test_seed_demo_data_is_idempotent_and_serves_representative_sections() -> None:
    first_output = StringIO()
    second_output = StringIO()

    call_command("seed_demo_data", stdout=first_output)
    workspace = Workspace.objects.get(slug="demo")
    demo_user = User.objects.get(email="demo@finanzr.local")
    AuditEvent.objects.create(
        workspace=workspace,
        event_type="demo.test",
        object_type="workspace",
    )
    SummaryPreference.objects.create(
        user=demo_user,
        workspace=workspace,
        included_section_ids=[],
        uses_section_ids=True,
    )
    PortfolioPreference.objects.create(
        user=demo_user,
        workspace=workspace,
        included_section_ids=[],
    )
    call_command("seed_demo_data", stdout=second_output)

    assert Workspace.objects.filter(slug="demo").count() == 1
    assert User.objects.filter(email="demo@finanzr.local").count() == 1
    assert User.objects.get(email="demo@finanzr.local").role == User.Role.DEMO
    assert Account.objects.filter(workspace__slug="demo").count() == 9
    assert Account.objects.filter(workspace__slug="demo", section__isnull=True).count() == 0
    assert (
        RealEstateInvestment.objects.filter(workspace__slug="demo", section__isnull=True).count()
        == 0
    )
    demo_workspace = Workspace.objects.get(slug="demo")
    assert SummaryPreference.objects.filter(workspace=demo_workspace).count() == 0
    assert PortfolioPreference.objects.filter(workspace=demo_workspace).count() == 0
    seeded_sections = list(
        WorkspaceSection.objects.filter(workspace=demo_workspace, archived_at__isnull=True)
    )
    assert [section.template_key for section in seeded_sections] == [
        "savings",
        "investment_accounts",
        "funds",
        "stocks_etfs",
        "crypto",
        "real_estate_crowdfunding",
    ]
    sections_by_template = {section.template_key: section for section in seeded_sections}
    assert "demo@finanzr.local" in second_output.getvalue()

    client = APIClient()
    login = client.post(
        "/api/auth/login",
        {"email": "demo@finanzr.local", "password": DEMO_PASSWORD},
        format="json",
    )

    assert login.status_code == 200
    session_payload = login.json()
    assert session_payload["role"] == "demo"
    assert session_payload["needs_onboarding"] is False
    assert len(session_payload["sections"]) == 6

    savings_id = str(sections_by_template["savings"].id)
    balances_id = str(sections_by_template["investment_accounts"].id)
    funds_id = str(sections_by_template["funds"].id)
    stocks_id = str(sections_by_template["stocks_etfs"].id)
    crypto_id = str(sections_by_template["crypto"].id)
    crowdfunding_id = str(sections_by_template["real_estate_crowdfunding"].id)

    assert len(client.get(f"/api/sections/{savings_id}/accounts").json()) == 3
    assert client.get(f"/api/sections/{savings_id}/history").status_code == 200

    balance_accounts = client.get(f"/api/sections/{balances_id}/accounts").json()
    assert len(balance_accounts) == 3
    for item in balance_accounts:
        assert UUID(item["id"])
        assert item["section_id"] == balances_id
        assert item["tracking_mode"] == "balance"
        assert UUID(item["workspace_id"]) == demo_workspace.pk
        assert item["workspace_name"] == demo_workspace.name
    balance_history = client.get(f"/api/sections/{balances_id}/history").json()
    assert len(balance_history) == 36

    assert len(client.get(f"/api/sections/{funds_id}/analysis").json()["positions"]) == 4
    assert len(client.get(f"/api/sections/{stocks_id}/analysis").json()["positions"]) == 4
    assert len(client.get(f"/api/sections/{crypto_id}/analysis").json()["positions"]) == 2
    assert len(client.get(f"/api/sections/{crowdfunding_id}/projects").json()) == 2

    blocked_write = client.post(
        f"/api/sections/{savings_id}/accounts",
        {"name": "No persistir", "platform": "Demo", "subtype": "Current"},
        format="json",
    )
    assert blocked_write.status_code == 403
    assert blocked_write.json()["detail"] == "La cuenta demo es de solo lectura"

    overview = client.get("/api/overview")
    assert overview.status_code == 200
    summary = overview.json()["summary"]
    portfolio = client.get("/api/portfolio-analysis").json()
    assert summary["total_liquid"] == 15500
    assert summary["total_invested"] == 26610
    assert summary["net_worth"] == 42110
    assert len(summary["section_breakdown"]) == 6
    assert portfolio["total"] > 25000
    assert len(portfolio["section_breakdown"]) == 6

    expected_prices = {
        "demo:fund:global:1": Decimal("51.4138984680"),
        "demo:fund:global:2": Decimal("58.8935012817"),
        "demo:fund:bond:1": Decimal("100.3751983643"),
        "demo:fund:bond:2": Decimal("99.9937973022"),
        "demo:fund:sp500:1": Decimal("14.0843000412"),
        "demo:fund:sp500:2": Decimal("14.6714000702"),
        "demo:fund:emerging:1": Decimal("240.4282989502"),
        "demo:fund:emerging:2": Decimal("315.8327026367"),
        "demo:stock:apple:1": Decimal("201.7460337064"),
        "demo:stock:apple:2": Decimal("259.9924197346"),
        "demo:stock:world:1": Decimal("109.2399978638"),
        "demo:stock:world:2": Decimal("119.5699996948"),
        "demo:stock:microsoft:1": Decimal("426.0272160230"),
        "demo:stock:microsoft:2": Decimal("354.7658479794"),
        "demo:stock:inditex:1": Decimal("53.4199981689"),
        "demo:stock:inditex:2": Decimal("53.4599990845"),
        "demo:crypto:btc:1": Decimal("76868.4140625000"),
        "demo:crypto:btc:2": Decimal("53440.2265625000"),
        "demo:crypto:eth:1": Decimal("2840.3762207031"),
        "demo:crypto:eth:2": Decimal("2056.5480957031"),
    }
    transactions = Transaction.objects.filter(account__workspace__slug="demo")
    assert {item.external_id: item.unit_price for item in transactions} == expected_prices
    world_etf = transactions.get(external_id="demo:stock:world:1").instrument
    assert world_etf.kind == Instrument.Kind.ETF
    for item in transactions:
        assert item.unit_price is not None
        calculated_amount = item.quantity * item.unit_price
        assert abs(calculated_amount - item.net_amount) < Decimal("0.00000001")

    expected_current_prices = {
        "DEMO-FUND-GLOBAL": Decimal("61.4591000000"),
        "DEMO-FUND-BOND": Decimal("99.3291000000"),
        "DEMO-FUND-SP500": Decimal("16.1110000000"),
        "DEMO-FUND-EMERGING": Decimal("289.5780000000"),
        "DEMO-STOCK-APPLE": Decimal("294.6311280000"),
        "DEMO-ETF-WORLD": Decimal("123.4800000000"),
        "DEMO-STOCK-MICROSOFT": Decimal("391.2390300000"),
        "DEMO-STOCK-INDITEX": Decimal("57.4800000000"),
        "DEMO-BTC": Decimal("56201.9700000000"),
        "DEMO-ETH": Decimal("1670.3500000000"),
    }
    assert {
        item.instrument.identifiers.get(is_primary=True).value: item.close
        for item in WorkspaceMarketPriceOverride.objects.filter(workspace=demo_workspace)
        .select_related("instrument")
        .prefetch_related("instrument__identifiers")
    } == expected_current_prices


@pytest.mark.django_db
def test_demo_quotes_leave_existing_holdings_unchanged(
    traded_context: tuple[APIClient, User],
) -> None:
    client, _ = traded_context
    before = client.get("/api/portfolio-analysis")
    assert before.status_code == 200
    assert before.json()["total"] > 0
    quote_ids = set(MarketPrice.objects.values_list("pk", flat=True))

    call_command("seed_demo_data", stdout=StringIO())

    after = client.get("/api/portfolio-analysis")
    assert after.status_code == 200
    assert after.json() == before.json()
    assert set(MarketPrice.objects.values_list("pk", flat=True)) == quote_ids


@pytest.mark.django_db
def test_demo_reseed_removes_import_batches_and_preserves_moved_transactions(
    traded_context: tuple[APIClient, User],
) -> None:
    _, user = traded_context
    current = user.memberships.get().workspace
    call_command("seed_demo_data", stdout=StringIO())
    previous = Workspace.objects.get(slug="demo")
    demo_transaction = Transaction.objects.filter(account__workspace=previous).first()
    moved_transaction = Transaction.objects.filter(account__workspace=current).first()
    assert demo_transaction is not None and moved_transaction is not None
    batch = ImportBatch.objects.create(
        workspace=previous,
        account=demo_transaction.account,
        importer_slug="synthetic",
        source_filename="synthetic.csv",
        content_sha256="0" * 64,
        status=ImportBatch.Status.COMPLETED,
    )
    Transaction.objects.filter(pk__in=[demo_transaction.pk, moved_transaction.pk]).update(
        import_batch=batch
    )

    call_command("seed_demo_data", stdout=StringIO())

    assert not Workspace.objects.filter(pk=previous.pk).exists()
    assert not ImportBatch.objects.filter(pk=batch.pk).exists()
    moved_transaction.refresh_from_db()
    assert moved_transaction.import_batch_id is None
