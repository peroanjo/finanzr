"""Workspace export (finanzr-workspace-v5) response serializers."""

from typing import Any

from rest_framework import serializers

from apps.api.schemas.auth import ACCOUNT_TRACKING_MODES, UserSessionSerializer
from apps.api.schemas.budget import BudgetRowSerializer
from apps.api.schemas.instruments import InstrumentSerializer
from apps.api.schemas.market import StockSplitResponseSerializer
from apps.api.schemas.overview import SummaryResponseSerializer
from apps.api.schemas.portfolio import ManualAssetResponseSerializer
from apps.api.schemas.real_estate import RealEstateResponseSerializer
from apps.api.schemas.sections import (
    INSTRUMENT_KINDS,
    PREFERENCE_SCOPES,
    BalanceSnapshotResponseSerializer,
    SectionResponseSerializer,
)
from apps.api.schemas.transactions import (
    TRANSACTION_CASH_FLOW_TYPES,
    TRANSACTION_OPERATION_TYPES,
)

CASHFLOW_ENTRY_TYPES = ("contribution", "reinvestment", "capital_return", "profit")


class WorkspaceExportPreferenceSerializer(serializers.Serializer[dict[str, Any]]):
    included_section_ids = serializers.ListField(child=serializers.UUIDField())
    include_manual_assets = serializers.BooleanField()
    scope = serializers.ChoiceField(choices=PREFERENCE_SCOPES)


class WorkspaceExportPreferencesSerializer(serializers.Serializer[dict[str, Any]]):
    overview = WorkspaceExportPreferenceSerializer()
    portfolio = WorkspaceExportPreferenceSerializer()


class WorkspaceExportAccountSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    section_id = serializers.UUIDField(allow_null=True)
    name = serializers.CharField()
    tracking_mode = serializers.ChoiceField(choices=ACCOUNT_TRACKING_MODES)
    subtype = serializers.CharField(allow_blank=True)
    platform = serializers.CharField(allow_blank=True)
    importer_slug = serializers.CharField(allow_blank=True)
    currency = serializers.CharField()
    archived_at = serializers.DateTimeField(allow_null=True)
    workspace_id = serializers.UUIDField()


class WorkspaceExportTransactionSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    account_id = serializers.UUIDField()
    section_id = serializers.UUIDField(allow_null=True)
    instrument_id = serializers.UUIDField()
    instrument_kind = serializers.ChoiceField(choices=INSTRUMENT_KINDS)
    trade_date = serializers.DateField()
    settlement_date = serializers.DateField(allow_null=True)
    operation_type = serializers.ChoiceField(choices=TRANSACTION_OPERATION_TYPES)
    cash_flow_type = serializers.ChoiceField(choices=TRANSACTION_CASH_FLOW_TYPES)
    quantity = serializers.FloatField()
    quantity_exact = serializers.CharField()
    unit_price = serializers.FloatField(allow_null=True)
    fee = serializers.FloatField()
    net_amount = serializers.FloatField()
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    base_unit_price = serializers.FloatField(allow_null=True)
    base_net_amount = serializers.FloatField(allow_null=True)
    base_fee = serializers.FloatField(allow_null=True)
    fx_rate_to_base = serializers.FloatField(allow_null=True)
    fx_rate_date = serializers.DateField(allow_null=True)
    fx_source = serializers.CharField(allow_blank=True)
    market = serializers.CharField(allow_blank=True)
    provider_operation_type = serializers.CharField(allow_blank=True)
    is_saveback = serializers.BooleanField()


class ExportInstrumentSerializer(InstrumentSerializer):
    market_error = serializers.ChoiceField(
        choices=("conflicting_market_settings",),
        allow_null=True,
        help_text="Visible account owners have different market settings for this instrument.",
    )


class ExportStockSplitSerializer(StockSplitResponseSerializer):
    workspace_id = serializers.UUIDField()
    market_error = serializers.ChoiceField(
        choices=("conflicting_market_settings",),
        allow_null=True,
        help_text="This split belongs to one owner in a conflicted market scope.",
    )


class WorkspaceExportMarketPriceSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    instrument_kind = serializers.ChoiceField(choices=INSTRUMENT_KINDS)
    quoted_at = serializers.DateTimeField()
    close = serializers.FloatField()
    currency = serializers.CharField()
    base_close = serializers.FloatField(allow_null=True)
    base_currency = serializers.CharField()
    fx_rate_to_base = serializers.FloatField(allow_null=True)
    fx_rate_date = serializers.DateField(allow_null=True)
    fx_source = serializers.CharField(allow_blank=True)
    source = serializers.CharField()  # type: ignore[assignment]
    fx_error = serializers.CharField(allow_null=True)
    workspace_id = serializers.UUIDField(allow_null=True, help_text="Null for provider quotes.")
    market_error = serializers.ChoiceField(
        choices=("conflicting_market_settings",),
        allow_null=True,
        help_text="Only the native price is exported when owner market settings conflict.",
    )


class WorkspaceExportCashflowEntrySerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    flow_type = serializers.ChoiceField(choices=CASHFLOW_ENTRY_TYPES)
    effective_date = serializers.DateField(allow_null=True)
    amount = serializers.FloatField()
    withholding_rate = serializers.FloatField(allow_null=True)
    is_external = serializers.BooleanField()
    source_note = serializers.CharField(allow_blank=True)


class WorkspaceExportCashflowProjectSerializer(RealEstateResponseSerializer):
    section_id = serializers.UUIDField(allow_null=True)
    workspace_id = serializers.UUIDField()
    archived_at = serializers.DateTimeField(allow_null=True)
    effective_default_tax_rate = serializers.FloatField()
    cash_flows = WorkspaceExportCashflowEntrySerializer(many=True)


class ExportManualAssetSerializer(ManualAssetResponseSerializer):
    valued_at = serializers.DateField()
    archived_at = serializers.DateTimeField(allow_null=True)


class WorkspaceExportResponseSerializer(serializers.Serializer[dict[str, Any]]):
    format = serializers.ChoiceField(choices=("finanzr-workspace-v5",))
    workspace = UserSessionSerializer()
    summary = SummaryResponseSerializer()
    sections = SectionResponseSerializer(many=True)
    preferences = WorkspaceExportPreferencesSerializer()
    accounts = WorkspaceExportAccountSerializer(many=True)
    account_snapshots = BalanceSnapshotResponseSerializer(many=True)
    instruments = ExportInstrumentSerializer(many=True)
    transactions = WorkspaceExportTransactionSerializer(many=True)
    market_prices = WorkspaceExportMarketPriceSerializer(many=True)
    stock_splits = ExportStockSplitSerializer(many=True)
    cashflow_projects = WorkspaceExportCashflowProjectSerializer(many=True)
    manual_assets = ExportManualAssetSerializer(many=True)
    budget = BudgetRowSerializer(many=True)
