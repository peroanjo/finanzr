"""Account, catalog, and transaction operations for traded sections."""

from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import SAFE_METHODS
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Account
from apps.accounts.services import delete_traded_account
from apps.api.context import workspace
from apps.api.market_data_projection import instrument_row
from apps.api.permissions import forbidden_if_readonly
from apps.api.projection import identifier
from apps.api.schemas import sections as schemas
from apps.api.section_account_access import (
    SectionWriteConflict,
    lock_section_accounts_for_write,
    lock_section_for_write,
    section_account_rows,
    update_account_metadata,
)
from apps.api.section_balance_views import balance_account, balance_accounts
from apps.api.section_traded_queries import (
    instrument_identity,
    section_analysis,
    section_instruments,
    section_performance,
    section_transactions,
    selected_account,
    traded_accounts,
)
from apps.api.transaction_projection import transaction_row
from apps.api.uploads import upload
from apps.market_data import services as catalog
from apps.market_data.fx import CurrencyConversionError
from apps.market_data.identifier_validation import InstrumentIdentifierError
from apps.market_data.models import Instrument, InstrumentIdentifier
from apps.transactions import services as trades
from apps.transactions.models import Transaction
from apps.workspaces.models import AssetShare, WorkspaceSection
from apps.workspaces.section_compatibility import importer_instrument_kind
from apps.workspaces.section_templates import SectionEngine
from finanzr.importers import importers

QUANTITY_STEP = Decimal("0.00000001")

LEGACY_ACCOUNT_KIND: dict[str, str] = {
    Instrument.Kind.FUND: Account.Kind.FUNDS,
    Instrument.Kind.STOCK: Account.Kind.STOCKS,
    Instrument.Kind.ETF: Account.Kind.STOCKS,
    Instrument.Kind.CRYPTO: Account.Kind.CRYPTO,
}


def traded_section(request: Request, section_id: UUID) -> WorkspaceSection:
    section = get_object_or_404(workspace(request).sections, pk=section_id)
    if section.engine != SectionEngine.TRADED_PORTFOLIO:
        raise ValidationError({"error": _("The section does not track traded holdings")})
    if request.method not in SAFE_METHODS and section.archived_at is not None:
        raise SectionWriteConflict(_("The section is archived"))
    return section


def _account_rows(
    request: Request, section: WorkspaceSection, items: list[Account]
) -> list[dict[str, Any]]:
    account_ids = [item.pk for item in items]
    share_configs: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    if account_ids:
        for account_id, target_config in AssetShare.objects.filter(
            account_id__in=account_ids,
            target_section__engine=SectionEngine.TRADED_PORTFOLIO,
        ).values_list("account_id", "target_section__config"):
            if isinstance(target_config, dict):
                share_configs[account_id].append(target_config)
    catalog_importers = [(row["slug"], _importer_kind(row["slug"])) for row in importers.catalog()]
    section_kinds = list(section.config["allowed_instrument_kinds"])

    def capabilities(item: Account) -> dict[str, Any]:
        placement_configs = [section.config]
        if item.section is not None and item.section.engine == SectionEngine.TRADED_PORTFOLIO:
            placement_configs.append(item.section.config)
        placement_configs.extend(share_configs.get(item.pk, ()))
        allowed_kinds = [
            kind
            for kind in section_kinds
            if all(kind in cfg.get("allowed_instrument_kinds", ()) for cfg in placement_configs)
        ]
        owner_config = (
            item.section.config
            if item.section is not None and item.section.engine == SectionEngine.TRADED_PORTFOLIO
            else section.config
        )
        enable_transfers = bool(
            section.config.get("enable_transfers")
            and owner_config.get("enable_transfers")
            and Instrument.Kind.FUND in allowed_kinds
        )
        enable_savebacks = bool(
            section.config.get("enable_savebacks")
            and owner_config.get("enable_savebacks")
            and any(kind in allowed_kinds for kind in (Instrument.Kind.STOCK, Instrument.Kind.ETF))
        )
        allowed_importers = [slug for slug, kind in catalog_importers if kind in allowed_kinds]
        return {
            "importer_slug": item.importer_slug,
            "allowed_instrument_kinds": allowed_kinds,
            "enable_transfers": enable_transfers,
            "enable_savebacks": enable_savebacks,
            "allowed_importer_slugs": allowed_importers,
        }

    return section_account_rows(request, section, items, capabilities)


def _importer_kind(slug: str) -> str | None:
    try:
        return importer_instrument_kind(slug)
    except ModelValidationError as exc:
        raise ValidationError({"error": exc.messages[0]}) from exc


def _apply_importer(item: Account, data: dict[str, Any]) -> str | None:
    slug = data.get("importer_slug", "")
    item.importer_slug = "" if slug in {"manual", "none"} else slug
    return _importer_kind(item.importer_slug)


def _traded_accounts(request: Request, section: WorkspaceSection) -> Response:
    if request.method != "POST":
        items = traded_accounts(section).select_related("workspace", "provider", "section")
        return Response(_account_rows(request, section, list(items)))
    section = lock_section_for_write(section)
    if denied := forbidden_if_readonly(request):
        return denied
    serializer = schemas.TradedAccountCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    item = Account(
        workspace=section.workspace,
        section=section,
        tracking_mode=Account.TrackingMode.TRADED,
        currency=section.workspace.base_currency,
    )
    importer_kind = _apply_importer(item, data)
    item.kind = LEGACY_ACCOUNT_KIND[importer_kind or section.config["allowed_instrument_kinds"][0]]
    update_account_metadata(item, data)
    try:
        item.save()
    except ModelValidationError as exc:
        raise ValidationError({"error": exc.messages[0]}) from exc
    return Response(_account_rows(request, section, [item])[0], status=201)


def _traded_account(request: Request, section: WorkspaceSection, account_id: UUID) -> Response:
    section, items = lock_section_accounts_for_write(
        request,
        section,
        traded_accounts,
        account_id,
        delete_resource=request.method == "DELETE",
    )
    item = items[account_id]
    if request.method == "DELETE":
        delete_traded_account(item)
        return Response({"ok": True})

    serializer = schemas.TradedAccountUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    fields = update_account_metadata(item, data)
    if "importer_slug" in data:
        if (kind := _apply_importer(item, data)) is not None:
            item.kind = LEGACY_ACCOUNT_KIND[kind]
            fields.append("kind")
        fields.append("importer_slug")
    if fields:
        try:
            item.save(update_fields=[*fields, "updated_at"])
        except ModelValidationError as exc:
            raise ValidationError({"error": exc.messages[0]}) from exc
    return Response(_account_rows(request, section, [item])[0])


@api_view(["GET", "POST"])
@transaction.atomic
def section_accounts(request: Request, section_id: UUID) -> Response:
    section = get_object_or_404(workspace(request).sections, pk=section_id)
    if section.engine == SectionEngine.BALANCE_ACCOUNTS:
        return balance_accounts(request, section)
    if section.engine == SectionEngine.TRADED_PORTFOLIO:
        return _traded_accounts(request, section)
    raise ValidationError({"error": _("The section does not track accounts")})


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def section_account(request: Request, section_id: UUID, account_id: UUID) -> Response:
    section = get_object_or_404(workspace(request).sections, pk=section_id)
    if section.engine == SectionEngine.BALANCE_ACCOUNTS:
        return balance_account(request, section, account_id)
    if section.engine == SectionEngine.TRADED_PORTFOLIO:
        return _traded_account(request, section, account_id)
    raise ValidationError({"error": _("The section does not track accounts")})


def _instrument_row(item: Instrument) -> dict[str, Any]:
    value = instrument_identity(item)
    provider = item.metadata.get("provider", item.metadata.get("gestora"))
    return {
        **instrument_row(item),
        "isin": value if item.kind != Instrument.Kind.CRYPTO else "",
        "symbol": value if item.kind == Instrument.Kind.CRYPTO else "",
        "ticker": identifier(item, InstrumentIdentifier.Scheme.YAHOO),
        "provider": provider if isinstance(provider, str) and provider else None,
    }


def _require_allowed(section: WorkspaceSection, kind: str) -> None:
    if kind not in section.config["allowed_instrument_kinds"]:
        raise ValidationError({"error": _("The asset does not belong in this section")})


def lock_traded_catalog_section(
    section: WorkspaceSection, instrument_id: UUID | None = None
) -> WorkspaceSection:
    """Serialize market and catalog writes with changes to visible account placement."""

    def shared_accounts(current: WorkspaceSection) -> QuerySet[Account]:
        accounts = traded_accounts(current).exclude(workspace_id=current.workspace_id)
        if instrument_id is not None:
            accounts = accounts.filter(transactions__instrument_id=instrument_id)
        else:
            accounts = accounts.filter(
                transactions__instrument__kind__in=current.config["allowed_instrument_kinds"]
            )
        return accounts

    owner_ids = set(shared_accounts(section).values_list("workspace_id", flat=True))
    section = lock_section_for_write(section, *owner_ids)
    accounts = shared_accounts(section)
    if accounts.exclude(workspace_id__in=owner_ids).exists():
        raise SectionWriteConflict(_("The visible accounts changed. Try again."))
    if accounts.filter(section__archived_at__isnull=False).exists():
        raise SectionWriteConflict(_("The account's owning section is archived"))
    return section


@api_view(["GET", "POST"])
@transaction.atomic
def section_traded_instruments(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    if request.method != "POST":
        return Response([_instrument_row(item) for item in section_instruments(section)])
    section = lock_section_for_write(section)
    if denied := forbidden_if_readonly(request):
        return denied

    serializer = schemas.SectionInstrumentCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    kind = data.pop("kind")
    _require_allowed(section, kind)
    try:
        item = catalog.create_instrument(section.workspace, kind, data)
    except catalog.SharedCatalogConflict as exc:
        raise SectionWriteConflict(exc.public_message) from exc
    except InstrumentIdentifierError as exc:
        raise ValidationError(exc.detail) from exc
    except (catalog.CatalogWriteError, CurrencyConversionError) as exc:
        raise ValidationError({"error": exc.public_message}) from exc
    return Response(_instrument_row(item), status=201)


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def section_traded_instrument(request: Request, section_id: UUID, instrument_id: UUID) -> Response:
    section = lock_traded_catalog_section(traded_section(request, section_id), instrument_id)
    if denied := forbidden_if_readonly(request):
        return denied

    item = get_object_or_404(section_instruments(section), pk=instrument_id)
    links = item.workspace_links.filter(workspace=section.workspace)
    used_by_owner = item.transactions.filter(account__workspace=section.workspace).exists()
    if not (links.exists() or used_by_owner):
        raise PermissionDenied()
    if request.method == "DELETE":
        if used_by_owner or item.transactions.filter(account__in=traded_accounts(section)).exists():
            raise SectionWriteConflict(_("The instrument has transactions in this workspace"))
        # Remove this workspace's catalog entry, retaining global quotes and
        # any independent links held by other workspaces.
        links.delete()
        return Response({"ok": True})

    serializer = schemas.SectionInstrumentUpdateSerializer(
        data=request.data, context={"instrument_kind": item.kind}
    )
    serializer.is_valid(raise_exception=True)
    try:
        item = catalog.update_instrument(section.workspace, item, serializer.validated_data)
    except catalog.SharedCatalogConflict as exc:
        raise SectionWriteConflict(exc.public_message) from exc
    except InstrumentIdentifierError as exc:
        raise ValidationError(exc.detail) from exc
    except (catalog.CatalogWriteError, CurrencyConversionError) as exc:
        raise ValidationError({"error": exc.public_message}) from exc
    return Response(_instrument_row(item))


def _transaction_row(item: Transaction) -> dict[str, Any]:
    return {
        **transaction_row(item),
        "instrument_id": str(item.instrument_id),
        "instrument_kind": item.instrument.kind,
        "quantity": format(item.quantity, ".18f"),
        "unit_price": float(item.unit_price) if item.unit_price is not None else None,
    }


def _instrument_for_trade(section: WorkspaceSection, pk: UUID) -> Instrument:
    item = get_object_or_404(section_instruments(section, allowed_only=False), pk=pk)
    _require_allowed(section, item.kind)
    return item


def _save_transaction(
    section: WorkspaceSection,
    account: Account,
    data: dict[str, Any],
    original: Transaction | None = None,
    *,
    preserve_conversion: bool = False,
    preserve_saveback: bool = False,
    explicit_fx_rate: bool = False,
) -> Transaction:
    instrument = _instrument_for_trade(section, data["instrument_id"])
    config = section.config
    owner_config = account.section.config if account.section else config
    kind = instrument.kind
    same_holding = (
        original is not None
        and original.account_id == account.pk
        and original.instrument_id == instrument.pk
    )
    if (
        kind != Instrument.Kind.FUND
        and data.get("settlement_date")
        and not (same_holding and original and original.settlement_date == data["settlement_date"])
    ):
        raise ValidationError({"error": _("Only funds support settlement dates")})
    if (
        data["operation_type"]
        in {Transaction.OperationType.TRANSFER_IN, Transaction.OperationType.TRANSFER_OUT}
        and not (config.get("enable_transfers") and owner_config.get("enable_transfers"))
        and not (same_holding and original and original.operation_type == data["operation_type"])
    ):
        raise ValidationError(
            {"error": _("Transfers are disabled for this account in this section")}
        )
    if data.get("is_saveback") and not (
        kind in {Instrument.Kind.STOCK, Instrument.Kind.ETF}
        and (
            (config.get("enable_savebacks") and owner_config.get("enable_savebacks"))
            or (same_holding and original and original.is_saveback)
        )
    ):
        raise ValidationError(
            {"error": _("Savebacks are disabled for this account in this section")}
        )
    if (
        kind != Instrument.Kind.CRYPTO
        and data["quantity"] != data["quantity"].quantize(QUANTITY_STEP)
        and not (same_holding and original and original.quantity == data["quantity"])
    ):
        raise ValidationError(
            {"quantity": _("Use at most eight decimal places for this instrument")}
        )
    try:
        return trades.save_manual_transaction(
            kind=kind,
            account=account,
            instrument=instrument,
            data=data,
            item=original,
            preserve_conversion=preserve_conversion,
            preserve_saveback=preserve_saveback and same_holding,
            persist_fx_override=explicit_fx_rate and account.workspace_id == section.workspace_id,
            validate_precision=True,
        )
    except trades.ManualTransactionError as exc:
        raise ValidationError({"error": exc.public_message}) from exc
    except ModelValidationError as exc:
        raise ValidationError({"error": exc.messages[0]}) from exc


@api_view(["GET", "POST"])
@transaction.atomic
def section_traded_transactions(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    if request.method != "POST":
        account = selected_account(request, section)
        items = section_transactions(section, account)
        if kind := request.query_params.get("instrument_kind"):
            _require_allowed(section, kind)
            items = items.filter(instrument__kind=kind)
        return Response([_transaction_row(item) for item in items])

    serializer = schemas.SectionTransactionCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    account_id = data["account_id"]
    section, accounts = lock_section_accounts_for_write(
        request, section, traded_accounts, account_id
    )
    item = _save_transaction(section, accounts[account_id], data, explicit_fx_rate=True)
    return Response(_transaction_row(item), status=201)


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def section_traded_transaction(
    request: Request, section_id: UUID, transaction_id: UUID
) -> Response:
    section = traded_section(request, section_id)
    match = section_transactions(section).filter(pk=transaction_id)
    old_account_id = match.values_list("account_id", flat=True).first()
    if old_account_id is None:
        lock_section_for_write(section)
        raise Http404

    updates = {}
    if request.method == "PATCH":
        serializer = schemas.SectionTransactionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updates = serializer.validated_data
    account_id = updates.get("account_id", old_account_id)
    section, accounts = lock_section_accounts_for_write(
        request, section, traded_accounts, old_account_id, account_id
    )
    original = get_object_or_404(
        section_transactions(section)
        .select_for_update(of=("self",))
        .filter(account_id=old_account_id),
        pk=transaction_id,
    )
    if request.method == "DELETE":
        original.delete()
        return Response({"ok": True})

    data = {
        field: getattr(original, field)
        for field in (
            "instrument_id",
            "trade_date",
            "settlement_date",
            "operation_type",
            "quantity",
            "unit_price",
            "net_amount",
            "fee",
            "currency",
            "is_saveback",
        )
    }
    data.update(updates)
    account = accounts[account_id]
    fx_fields = {"fx_rate_to_base", "fx_rate_date", "fx_source"}
    same_fx_context = (
        (data["settlement_date"] or data["trade_date"])
        == (original.settlement_date or original.trade_date)
        and data["currency"] == original.currency
        and not fx_fields.intersection(updates)
    )
    amounts = ("unit_price", "net_amount", "fee")
    preserve_conversion = same_fx_context and all(
        data[field] == getattr(original, field) for field in amounts
    )
    if same_fx_context and not preserve_conversion:
        data.update({field: getattr(original, field) for field in fx_fields})
    item = _save_transaction(
        section,
        account,
        data,
        original,
        preserve_conversion=preserve_conversion,
        preserve_saveback="is_saveback" not in updates,
        explicit_fx_rate="fx_rate_to_base" in updates,
    )
    return Response(_transaction_row(item))


@api_view(["GET"])
def section_traded_analysis(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    try:
        return Response(section_analysis(request, section))
    except CurrencyConversionError as exc:
        return Response({"error": exc.public_message}, status=502)


@api_view(["GET"])
def section_traded_performance(request: Request, section_id: UUID) -> Response:
    return section_performance(request, traded_section(request, section_id))


@api_view(["GET"])
def section_traded_importers(request: Request, section_id: UUID) -> Response:
    section = traded_section(request, section_id)
    kinds = section.config["allowed_instrument_kinds"]
    return Response([row for row in importers.catalog() if _importer_kind(row["slug"]) in kinds])


@api_view(["POST"])
@parser_classes([MultiPartParser])
def section_traded_import(request: Request, section_id: UUID, account_id: UUID) -> Response:
    section = traded_section(request, section_id)
    account = get_object_or_404(traded_accounts(section), pk=account_id)
    kind = _importer_kind(account.importer_slug)
    if kind is None:
        raise ValidationError({"error": _("The account does not have an active importer")})
    return upload(
        request, account.importer_slug, account.kind, kind, account=account, section=section
    )
