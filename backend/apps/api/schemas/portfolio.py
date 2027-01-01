"""Manual asset, position, portfolio analysis, and performance serializers."""

from typing import Any

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer
from apps.api.schemas.sections import PREFERENCE_SCOPES, SectionBreakdownSerializer
from apps.workspaces.section_templates import PatrimonyBucket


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
    patrimony_bucket = serializers.ChoiceField(choices=PatrimonyBucket.values, required=False)
    section_id = serializers.UUIDField(required=False)
    section_name = serializers.CharField(required=False)
    currency = serializers.CharField(required=False)


class PortfolioAnalysisResponseSerializer(serializers.Serializer[dict[str, Any]]):
    total = serializers.FloatField()
    items = PortfolioAnalysisItemSerializer(many=True)


class SectionPortfolioFieldsSerializer(serializers.Serializer[dict[str, Any]]):
    """Additional fields returned for section-based workspaces."""

    portfolio_section_ids = serializers.ListField(child=serializers.UUIDField(), required=False)
    portfolio_include_manual_assets = serializers.BooleanField(required=False)
    portfolio_preference_scope = serializers.ChoiceField(choices=PREFERENCE_SCOPES, required=False)
    section_breakdown = SectionBreakdownSerializer(many=True, required=False)
    manual_assets_value = serializers.FloatField(required=False)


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
