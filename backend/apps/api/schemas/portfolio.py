"""Manual asset, position, portfolio analysis, and performance serializers."""

from typing import Any

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer


class ManualAssetRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=True, allow_blank=False, max_length=200)
    asset_class = serializers.CharField(required=True, allow_blank=False, max_length=80)
    subtype = serializers.CharField(required=False, allow_blank=True, max_length=120)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    value = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)


class ManualAssetUpdateRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=False, allow_blank=False, max_length=200)
    asset_class = serializers.CharField(required=False, allow_blank=False, max_length=80)
    subtype = serializers.CharField(required=False, allow_blank=True, max_length=120)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    value = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)


class ManualAssetResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    asset_class = serializers.CharField()
    subtype = serializers.CharField()
    platform = serializers.CharField()
    value = serializers.FloatField()
    currency = serializers.CharField()


class NativePositionResponseSerializer(serializers.Serializer[dict[str, Any]]):
    """Common public DTO for a calculated traded position."""

    instrument_id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=("fund", "stock", "crypto"))
    name = serializers.CharField()
    quantity = serializers.FloatField()
    cost = serializers.FloatField()
    current_price = serializers.FloatField(allow_null=True)
    current_value = serializers.FloatField(allow_null=True)
    unrealized_pnl = serializers.FloatField(allow_null=True)
    realized_pnl = serializers.FloatField(allow_null=True)
    currency = serializers.CharField()
    base_currency = serializers.CharField()


class NativeFundPositionResponseSerializer(NativePositionResponseSerializer):
    """Fund-only classification and NAV fields."""

    kind = serializers.ChoiceField(choices=("fund",))
    asset_class = serializers.CharField()
    subtype = serializers.CharField()
    average_price = serializers.FloatField()
    return_percent = serializers.FloatField(allow_null=True)


class FundAnalysisResponseSerializer(serializers.Serializer[dict[str, Any]]):
    positions = NativeFundPositionResponseSerializer(many=True)
    realized_pnl = serializers.FloatField()
    base_currency = serializers.CharField()


class NativeStockPositionResponseSerializer(NativePositionResponseSerializer):
    """Stock position response with a literal discriminator."""

    kind = serializers.ChoiceField(choices=("stock",))


class NativeCryptoPositionResponseSerializer(NativePositionResponseSerializer):
    """Crypto position response with a literal discriminator."""

    kind = serializers.ChoiceField(choices=("crypto",))


class PortfolioAnalysisItemSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.CharField()
    nombre = serializers.CharField()
    identificador = serializers.CharField()
    clase = serializers.CharField()
    subtipo = serializers.CharField()
    cuenta = serializers.CharField()
    cuenta_id = serializers.CharField()
    plataforma = serializers.CharField()
    valor = serializers.FloatField()
    peso = serializers.FloatField()
    origen = serializers.CharField()


class PortfolioAnalysisResponseSerializer(serializers.Serializer[dict[str, Any]]):
    total = serializers.FloatField()
    items = PortfolioAnalysisItemSerializer(many=True)


class InvestmentPerformancePointSerializer(serializers.Serializer[dict[str, Any]]):
    date = serializers.DateField()
    value = serializers.FloatField()
    invested = serializers.FloatField()
    pnl = serializers.FloatField()
    pnl_percent = serializers.FloatField()


class InvestmentPerformanceResponseSerializer(serializers.Serializer[dict[str, Any]]):
    """Canonical performance envelope shared by all traded instrument kinds."""

    range = serializers.CharField()
    account_id = serializers.CharField()
    base_currency = serializers.CharField()
    data = InvestmentPerformancePointSerializer(many=True)  # type: ignore[assignment]
