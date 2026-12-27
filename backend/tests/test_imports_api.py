from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from apps.accounts.models import Account
from apps.api import uploads
from apps.imports.models import ImportBatch
from apps.imports.services import prepare_import
from apps.transactions.models import Transaction
from apps.users.models import User
from apps.workspaces.models import AssetShare, Workspace
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from tests.section_helpers import section_for, section_url


@pytest.mark.django_db(transaction=True)
def test_registered_parser_upload_is_persisted_and_deduplicated(
    traded_context: tuple[APIClient, User],
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    crypto_section = section_for(workspace, "crypto")
    account = Account.objects.get(workspace=workspace, kind=Account.Kind.CRYPTO)
    content = (
        b"txid,pair,time,type,price,cost,fee,vol\n"
        b"new-tx,BTC/EUR,2026-07-20 12:00:00,buy,100000,100,1,0.001\n"
    )
    uploaded = SimpleUploadedFile("trades.csv", content, content_type="text/csv")

    response = client.post(
        section_url(crypto_section, f"imports/{account.id}"),
        {"file": uploaded},
    )

    assert response.status_code == 200
    assert response.json() == {"imported": 1, "skipped": 0, "total": 1, "pares_ignorados": []}
    assert Transaction.objects.filter(external_id="new-tx").exists()
    imported = Transaction.objects.get(external_id="new-tx")
    assert UUID(str(imported.id))
    listed = client.get(section_url(crypto_section, "transactions"))
    assert listed.status_code == 200
    listed_row = next(row for row in listed.json() if row["id"] == str(imported.id))
    assert "operacion_id" not in listed_row
    assert {
        "id",
        "account_id",
        "asset_name",
        "trade_date",
        "operation_type",
        "cash_flow_type",
        "quantity",
        "unit_price",
        "net_amount",
        "fee",
        "currency",
    } <= set(listed_row)
    assert not {
        "external_id",
        "raw_metadata",
        "import_batch",
        "fecha_operacion",
        "tipo_operacion",
        "titulos",
        "precio_compra",
        "importe_neto",
        "comision",
    } & set(listed_row)

    duplicate = SimpleUploadedFile("again.csv", content, content_type="text/csv")
    response = client.post(
        section_url(crypto_section, f"imports/{account.id}"),
        {"file": duplicate},
    )
    assert response.json() == {"imported": 0, "skipped": 1, "total": 1, "duplicate": True}
    assert response.json()["duplicate"] is True


@pytest.mark.django_db(transaction=True)
def test_account_importer_is_compatible_and_drives_the_upload(
    traded_context: tuple[APIClient, User],
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    crypto_section = section_for(workspace, "crypto")

    incompatible = client.post(
        section_url(crypto_section, "accounts"),
        {
            "name": "Importador incorrecto",
            "platform": "Otro exchange",
            "importer_slug": "trade_republic",
        },
        format="json",
    )
    assert incompatible.status_code == 400
    assert "no es compatible" in incompatible.json()["error"]

    manual = client.post(
        section_url(crypto_section, "accounts"),
        {"name": "Manual crypto", "platform": "Otro exchange"},
        format="json",
    )
    assert manual.status_code == 201
    no_importer_upload = client.post(
        section_url(crypto_section, f"imports/{manual.json()['id']}"),
        {"file": SimpleUploadedFile("trades.csv", b"txid,pair\n", content_type="text/csv")},
    )
    assert no_importer_upload.status_code == 400

    account = next(
        item
        for item in client.get(section_url(crypto_section, "accounts")).json()
        if item["importer_slug"] == "kraken_spot"
    )
    content = (
        b"txid,pair,time,type,price,cost,fee,vol\n"
        b"bound-tx,BTC/EUR,2026-07-21 12:00:00,buy,100000,100,1,0.001\n"
    )
    response = client.post(
        section_url(crypto_section, f"imports/{account['id']}"),
        {"file": SimpleUploadedFile("trades.csv", content, content_type="text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["imported"] == 1
    batch = Transaction.objects.get(external_id="bound-tx").import_batch
    assert batch is not None
    assert batch.importer_slug == "kraken_spot"


@pytest.mark.django_db(transaction=True)
def test_upload_contract_rejects_unexpected_multipart_fields_and_unknown_accounts(
    traded_context: tuple[APIClient, User],
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    crypto_section = section_for(workspace, "crypto")
    account = Account.objects.get(workspace=workspace, kind=Account.Kind.CRYPTO)
    raw = b"not parsed because the multipart contract is rejected first"

    bound_account = client.post(
        section_url(crypto_section, f"imports/{account.id}"),
        {
            "file": SimpleUploadedFile("trades.csv", raw, content_type="text/csv"),
            "account_id": str(account.id),
        },
    )
    bound_unknown = client.post(
        section_url(crypto_section, f"imports/{account.id}"),
        {
            "file": SimpleUploadedFile("trades.csv", raw, content_type="text/csv"),
            "unexpected": "field",
        },
    )
    missing_account = client.post(
        section_url(crypto_section, f"imports/{uuid4()}"),
        {"file": SimpleUploadedFile("trades.csv", raw, content_type="text/csv")},
    )

    assert bound_account.status_code == 400
    assert bound_unknown.status_code == 400
    assert missing_account.status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("filename", "content"), [("trades.txt", b"invalid"), ("trades.csv", b"\xff")]
)
def test_section_upload_rejects_invalid_file_format(
    traded_context: tuple[APIClient, User], filename: str, content: bytes
) -> None:
    client, user = traded_context
    workspace = user.memberships.get().workspace
    crypto_section = section_for(workspace, "crypto")
    account = Account.objects.get(workspace=workspace, kind=Account.Kind.CRYPTO)

    response = client.post(
        section_url(crypto_section, f"imports/{account.id}"),
        {"file": SimpleUploadedFile(filename, content)},
    )

    assert response.status_code == 400


@pytest.mark.django_db
def test_account_bound_upload_rechecks_write_access_after_prepare(
    api_session: tuple[APIClient, User],
) -> None:
    client, user = api_session
    target_workspace = user.memberships.get().workspace
    target_section = section_for(target_workspace, "crypto")
    owner_workspace = Workspace.objects.create(
        name="Synthetic Owner", slug="synthetic-upload-owner", base_currency="EUR"
    )
    owner_section = section_for(owner_workspace, "crypto")
    shared_account = Account.objects.create(
        workspace=owner_workspace,
        section=owner_section,
        tracking_mode=Account.TrackingMode.TRADED,
        name="Shared Kraken",
        kind=Account.Kind.CRYPTO,
        importer_slug="kraken_spot",
    )
    share = AssetShare.objects.create(
        target=target_workspace,
        target_section=target_section,
        account=shared_account,
        access=AssetShare.Access.EDIT,
    )
    raw = (
        b"txid,pair,time,type,price,cost,fee,vol\n"
        b"revoked-tx,BTC/EUR,2026-07-20 12:00:00,buy,100000,100,1,0.001\n"
    )

    def downgrade_during_prepare(**kwargs: object) -> object:
        AssetShare.objects.filter(pk=share.pk).update(access=AssetShare.Access.READ)
        return prepare_import(**kwargs)  # type: ignore[arg-type]

    with patch.object(uploads, "prepare_import", side_effect=downgrade_during_prepare):
        response = client.post(
            section_url(target_section, f"imports/{shared_account.id}"),
            {"file": SimpleUploadedFile("trades.csv", raw, content_type="text/csv")},
        )

    assert response.status_code == 403
    assert ImportBatch.objects.count() == 0
    assert Transaction.objects.count() == 0
