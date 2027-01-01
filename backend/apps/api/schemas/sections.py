"""Section structure, management requests, and reporting metadata."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer
from apps.api.schemas.instruments import (
    InstrumentRequestSerializer,
    InstrumentSerializer,
    InstrumentUpdateRequestSerializer,
)
from apps.api.schemas.market import (
    FundChartPointSerializer,
    FundChartResponseSerializer,
    PriceRequestSerializer,
)
from apps.api.schemas.real_estate import (
    RealEstateMovementRequestSerializer,
    RealEstateRequestSerializer,
    RealEstateResponseSerializer,
    RealEstateUpdateRequestSerializer,
)
from apps.api.schemas.transactions import (
    TRANSACTION_OPERATION_TYPES,
    TransactionRequestSerializer,
    TransactionResponseSerializer,
)
from apps.market_data.models import Instrument
from apps.workspaces.section_templates import (
    SECTION_TEMPLATES,
    STARTER_KITS,
    PatrimonyBucket,
    SectionEngine,
)

INSTRUMENT_KINDS = tuple(Instrument.Kind.values)
STARTER_KIT_KEYS = tuple(STARTER_KITS)
PREFERENCE_SCOPES = ("personal", "workspace_default")


class SectionFieldsSerializer(StrictSerializer):
    name = serializers.CharField(max_length=120, required=False)
    slug = serializers.CharField(max_length=80, required=False)
    engine = serializers.ChoiceField(choices=SectionEngine.values, required=False)
    patrimony_bucket = serializers.ChoiceField(choices=PatrimonyBucket.values, required=False)
    icon = serializers.CharField(max_length=40, allow_blank=True, required=False)
    color = serializers.CharField(max_length=24, allow_blank=True, required=False)
    include_in_net_worth = serializers.BooleanField(required=False)
    include_in_portfolio = serializers.BooleanField(required=False)
    config = serializers.DictField(required=False)


class SectionCreateSerializer(SectionFieldsSerializer):
    template_key = serializers.ChoiceField(choices=tuple(SECTION_TEMPLATES), required=False)


class SectionUpdateSerializer(SectionFieldsSerializer):
    archived = serializers.BooleanField(required=False)


class SectionReorderSerializer(StrictSerializer):
    section_ids = serializers.ListField(child=serializers.UUIDField())


class SectionStarterKitSerializer(StrictSerializer):
    starter_kit = serializers.ChoiceField(choices=STARTER_KIT_KEYS)


class SectionMoveSerializer(StrictSerializer):
    kind = serializers.ChoiceField(choices=("account", "real_estate"))
    resource_id = serializers.UUIDField()


class SectionResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    workspace_id = serializers.UUIDField()
    name = serializers.CharField()
    slug = serializers.SlugField()
    engine = serializers.ChoiceField(choices=SectionEngine.values)
    template_key = serializers.CharField(allow_blank=True)
    patrimony_bucket = serializers.ChoiceField(choices=PatrimonyBucket.values)
    icon = serializers.CharField(allow_blank=True)
    color = serializers.CharField(allow_blank=True)
    sort_order = serializers.IntegerField(min_value=0)
    include_in_net_worth = serializers.BooleanField()
    include_in_portfolio = serializers.BooleanField()
    config = serializers.DictField()
    archived_at = serializers.DateTimeField(allow_null=True)
    owned_resource_count = serializers.IntegerField(min_value=0)
    incoming_share_count = serializers.IntegerField(min_value=0)


class SectionBreakdownSerializer(serializers.Serializer[dict[str, Any]]):
    section_id = serializers.UUIDField()
    slug = serializers.SlugField()
    name = serializers.CharField()
    engine = serializers.ChoiceField(choices=SectionEngine.values)
    patrimony_bucket = serializers.ChoiceField(choices=PatrimonyBucket.values)
    icon = serializers.CharField(allow_blank=True)
    color = serializers.CharField(allow_blank=True)
    value = serializers.FloatField()
    included = serializers.BooleanField()


class SectionTemplateSerializer(serializers.Serializer[dict[str, Any]]):
    key = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    engine = serializers.ChoiceField(choices=SectionEngine.values)
    patrimony_bucket = serializers.ChoiceField(choices=PatrimonyBucket.values)
    include_in_net_worth = serializers.BooleanField()
    include_in_portfolio = serializers.BooleanField()
    config = serializers.DictField()


class StarterKitSerializer(serializers.Serializer[dict[str, Any]]):
    key = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    template_keys = serializers.ListField(child=serializers.CharField())


class SectionCatalogSerializer(serializers.Serializer[dict[str, Any]]):
    templates = SectionTemplateSerializer(many=True)
    starter_kits = StarterKitSerializer(many=True)


class BalanceAccountUpdateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=160, required=False)
    platform = serializers.CharField(max_length=160, allow_blank=True, required=False)
    subtype = serializers.CharField(max_length=80, allow_blank=True, required=False)
    currency = serializers.CharField(max_length=3, required=False)


class BalanceAccountCreateSerializer(BalanceAccountUpdateSerializer):
    name = serializers.CharField(max_length=160)


class SectionAccountResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    section_id = serializers.UUIDField(help_text="Placement in the active workspace.")
    name = serializers.CharField()
    platform = serializers.CharField(allow_blank=True)
    subtype = serializers.CharField(allow_blank=True)
    currency = serializers.CharField()
    workspace_id = serializers.UUIDField(help_text="Workspace that owns the account.")
    workspace_name = serializers.CharField(allow_blank=True)
    is_shared = serializers.BooleanField()
    can_edit = serializers.BooleanField()
    can_delete = serializers.BooleanField()


class BalanceAccountResponseSerializer(SectionAccountResponseSerializer):
    tracking_mode = serializers.ChoiceField(choices=("balance",))
    allow_contributions = serializers.BooleanField()


class BalanceSnapshotUpdateSerializer(StrictSerializer):
    date = serializers.DateField(
        required=False, help_text="Normalized to the end of the selected month."
    )
    value = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    contribution = serializers.DecimalField(
        max_digits=24,
        decimal_places=8,
        required=False,
        help_text="Non-zero amounts require both sections to allow contributions.",
    )
    earnings = serializers.DecimalField(
        max_digits=24,
        decimal_places=8,
        required=False,
        allow_null=True,
        help_text="Send null to calculate earnings from the previous comparable close.",
    )


class BalanceSnapshotCreateSerializer(BalanceSnapshotUpdateSerializer):
    account_id = serializers.UUIDField()
    date = serializers.DateField(help_text="Normalized to the end of the selected month.")
    value = serializers.DecimalField(max_digits=24, decimal_places=8)
    contribution = serializers.DecimalField(
        max_digits=24,
        decimal_places=8,
        required=False,
        default=Decimal(0),
        help_text="Non-zero amounts require both sections to allow contributions.",
    )
    earnings = serializers.DecimalField(
        max_digits=24,
        decimal_places=8,
        required=False,
        allow_null=True,
        help_text="Calculated from the previous comparable close when omitted or null.",
    )


class BalanceSnapshotResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    account_id = serializers.UUIDField()
    date = serializers.DateField()
    value = serializers.DecimalField(
        max_digits=24,
        decimal_places=8,
        coerce_to_string=True,
        help_text="Exact balance in the snapshot currency.",
    )
    contribution = serializers.DecimalField(max_digits=24, decimal_places=8, coerce_to_string=True)
    earnings = serializers.DecimalField(max_digits=24, decimal_places=8, coerce_to_string=True)
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    base_value = serializers.FloatField(allow_null=True)
    base_contribution = serializers.FloatField(allow_null=True)
    base_earnings = serializers.FloatField(allow_null=True)
    fx_rate_to_base = serializers.FloatField(allow_null=True)
    fx_rate_date = serializers.DateField(allow_null=True)
    fx_source = serializers.CharField(allow_blank=True)


class TradedAccountUpdateSerializer(BalanceAccountUpdateSerializer):
    importer_slug = serializers.CharField(
        max_length=80,
        allow_blank=True,
        required=False,
        help_text="For traded sections only. Leave blank for manual entry.",
    )


class TradedAccountCreateSerializer(TradedAccountUpdateSerializer):
    name = serializers.CharField(max_length=160)


class TradedAccountResponseSerializer(SectionAccountResponseSerializer):
    tracking_mode = serializers.ChoiceField(choices=("traded",))
    importer_slug = serializers.CharField(allow_blank=True)
    allowed_instrument_kinds = serializers.ListField(
        child=serializers.ChoiceField(choices=INSTRUMENT_KINDS),
        help_text="Instrument kinds permitted for this account across its section placements.",
    )
    enable_transfers = serializers.BooleanField(
        help_text="Whether fund transfers are allowed for this account in this section.",
    )
    enable_savebacks = serializers.BooleanField(
        help_text="Whether equity savebacks are allowed for this account in this section.",
    )
    allowed_importer_slugs = serializers.ListField(
        child=serializers.CharField(),
        help_text="Importer slugs compatible with all placements of this account.",
    )


class SectionInstrumentCreateSerializer(InstrumentRequestSerializer):
    kind = serializers.ChoiceField(choices=INSTRUMENT_KINDS)
    provider = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=160
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if isinstance(self.context, dict):
            self.context["instrument_kind"] = attrs["kind"]
        return super().validate(attrs)


class SectionInstrumentUpdateSerializer(InstrumentUpdateRequestSerializer):
    provider = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=160
    )


class SectionInstrumentResponseSerializer(InstrumentSerializer):
    isin = serializers.CharField(allow_blank=True)
    symbol = serializers.CharField(allow_blank=True)
    ticker = serializers.CharField(allow_blank=True)
    provider = serializers.CharField(allow_null=True)


class SectionTransactionCreateSerializer(TransactionRequestSerializer):
    instrument_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=36, decimal_places=18)
    unit_price = serializers.DecimalField(max_digits=24, decimal_places=10)
    is_saveback = serializers.BooleanField(required=False)


class SectionTransactionUpdateSerializer(SectionTransactionCreateSerializer):
    trade_date = serializers.DateField(required=False)
    operation_type = serializers.ChoiceField(choices=TRANSACTION_OPERATION_TYPES, required=False)
    account_id = serializers.UUIDField(required=False)
    instrument_id = serializers.UUIDField(required=False)
    quantity = serializers.DecimalField(max_digits=36, decimal_places=18, required=False)
    unit_price = serializers.DecimalField(max_digits=24, decimal_places=10, required=False)
    net_amount = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    fee = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)


class SectionTransactionResponseSerializer(TransactionResponseSerializer):
    instrument_id = serializers.UUIDField()
    instrument_kind = serializers.ChoiceField(choices=INSTRUMENT_KINDS)
    quantity = serializers.DecimalField(  # type: ignore[assignment]
        max_digits=36,
        decimal_places=18,
        coerce_to_string=True,
        help_text="Exact stored decimal quantity.",
    )
    unit_price = serializers.FloatField(allow_null=True)
    isin = serializers.CharField(required=False)
    symbol = serializers.CharField(required=False)
    is_saveback = serializers.BooleanField(required=False)


class SectionPriceRequestSerializer(PriceRequestSerializer):
    instrument_id = serializers.UUIDField()


class SectionChartPointSerializer(FundChartPointSerializer):
    date = serializers.CharField(help_text="ISO date or datetime depending on the interval.")  # type: ignore[assignment]
    open = serializers.FloatField(required=False)
    high = serializers.FloatField(required=False)
    low = serializers.FloatField(required=False)


class SectionChartResponseSerializer(FundChartResponseSerializer):
    data = SectionChartPointSerializer(many=True)


class SectionPositionSerializer(serializers.Serializer[dict[str, Any]]):
    instrument_id = serializers.UUIDField()
    instrument_kind = serializers.ChoiceField(choices=INSTRUMENT_KINDS)
    name = serializers.CharField()
    identifier = serializers.CharField()
    ticker = serializers.CharField(allow_blank=True)
    quantity = serializers.FloatField()
    quantity_exact = serializers.CharField(
        required=False, help_text="Exact decimal quantity for crypto positions."
    )
    cost = serializers.FloatField()
    average_price = serializers.FloatField(allow_null=True)
    current_price = serializers.FloatField(allow_null=True)
    current_value = serializers.FloatField(allow_null=True)
    unrealized_pnl = serializers.FloatField(allow_null=True)
    realized_pnl = serializers.FloatField()
    return_percent = serializers.FloatField(
        allow_null=True, help_text="Fractional return (0.25 is 25%)."
    )
    currency = serializers.CharField()
    quote_currency = serializers.CharField()
    base_currency = serializers.CharField()
    asset_class = serializers.CharField(allow_null=True)
    subtype = serializers.CharField(allow_null=True)


class SectionAnalysisResponseSerializer(serializers.Serializer[dict[str, Any]]):
    positions = SectionPositionSerializer(many=True)
    realized_pnl = serializers.FloatField()
    realized_pnl_by_kind = serializers.DictField(child=serializers.FloatField())
    base_currency = serializers.CharField()
    allowed_instrument_kinds = serializers.ListField(
        child=serializers.ChoiceField(choices=INSTRUMENT_KINDS)
    )


class SectionImportResponseSerializer(serializers.Serializer[dict[str, Any]]):
    imported = serializers.IntegerField(min_value=0)
    skipped = serializers.IntegerField(min_value=0)
    total = serializers.IntegerField(min_value=0)
    duplicate = serializers.BooleanField(required=False)
    pares_ignorados = serializers.ListField(child=serializers.CharField(), required=False)


class SectionImporterFormatSerializer(serializers.Serializer[dict[str, Any]]):
    extension = serializers.CharField()
    label = serializers.CharField()  # type: ignore[assignment]
    description = serializers.CharField()


class SectionImporterFieldSerializer(serializers.Serializer[dict[str, Any]]):
    name = serializers.CharField()
    label = serializers.CharField()  # type: ignore[assignment]
    description = serializers.CharField()
    example = serializers.CharField()
    required = serializers.BooleanField()  # type: ignore[assignment]
    position = serializers.IntegerField(allow_null=True)


class SectionImporterSerializer(serializers.Serializer[dict[str, Any]]):
    slug = serializers.CharField()
    display_name = serializers.CharField()
    target = serializers.CharField()
    target_label = serializers.CharField()
    input_kind = serializers.CharField()
    accepted_extensions = serializers.ListField(child=serializers.CharField())
    required_fields = serializers.ListField(child=serializers.CharField())
    formats = SectionImporterFormatSerializer(many=True)
    fields = SectionImporterFieldSerializer(many=True)  # type: ignore[assignment]
    rules = serializers.ListField(child=serializers.CharField())
    source_instructions = serializers.CharField()
    description = serializers.CharField(allow_blank=True)


class CashflowProjectMovementRequestSerializer(RealEstateMovementRequestSerializer):
    withholding_rate = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
    )


class CashflowProjectCreateSerializer(RealEstateRequestSerializer):
    movements = CashflowProjectMovementRequestSerializer(many=True, required=False)


class CashflowProjectUpdateSerializer(RealEstateUpdateRequestSerializer):
    movements = CashflowProjectMovementRequestSerializer(many=True, required=False)


class CashflowProjectResponseSerializer(RealEstateResponseSerializer):
    section_id = serializers.UUIDField(help_text="Placement in the active workspace.")
    effective_default_tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, coerce_to_string=False
    )
    workspace_id = serializers.UUIDField(help_text="Workspace that owns the project.")
    workspace_name = serializers.CharField(allow_blank=True)
    is_shared = serializers.BooleanField()
    can_edit = serializers.BooleanField()
    can_delete = serializers.BooleanField()
