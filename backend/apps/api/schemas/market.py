"""Market prices, exchange rates, charts, and stock split serializers."""

from decimal import Decimal
from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer


class StockSplitRequestSerializer(StrictSerializer):
    instrument_id = serializers.UUIDField(required=True)
    effective_date = serializers.DateField(required=True)
    ratio = serializers.DecimalField(max_digits=24, decimal_places=12, required=True)
    source = serializers.CharField(
        required=False, allow_blank=False, max_length=120, default="manual"
    )  # type: ignore[assignment]

    def validate_ratio(self, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= 0:
            raise serializers.ValidationError(_("Ratio must be finite and greater than zero."))
        return value


class StockSplitResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    effective_date = serializers.DateField()
    ratio = serializers.DecimalField(max_digits=24, decimal_places=12, coerce_to_string=False)
    source = serializers.CharField()  # type: ignore[assignment]


class PriceRequestSerializer(StrictSerializer):
    """Native workspace price override request addressed by instrument UUID."""

    close = serializers.DecimalField(max_digits=24, decimal_places=10, required=True)
    currency = serializers.CharField(required=False, max_length=4, allow_blank=False)


class FxRateRequestSerializer(serializers.Serializer[dict[str, Any]]):
    quote_currency = serializers.CharField(required=False)
    base_currency = serializers.CharField(required=False)
    rate_date = serializers.DateField(required=False)
    rate = serializers.DecimalField(max_digits=24, decimal_places=12, required=True)


class FxRateUpdateRequestSerializer(FxRateRequestSerializer):
    rate = serializers.DecimalField(max_digits=24, decimal_places=12, required=False)


class PriceResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    instrument_id = serializers.UUIDField()
    quoted_at = serializers.DateTimeField()
    close = serializers.DecimalField(max_digits=24, decimal_places=10, coerce_to_string=False)
    currency = serializers.CharField()
    base_close = serializers.DecimalField(max_digits=24, decimal_places=10, coerce_to_string=False)
    base_currency = serializers.CharField()
    fx_rate_to_base = serializers.DecimalField(
        max_digits=24, decimal_places=12, coerce_to_string=False
    )
    fx_rate_date = serializers.DateField()
    fx_source = serializers.CharField()
    source = serializers.CharField()  # type: ignore[assignment]


class PriceFetchResultSerializer(serializers.Serializer[dict[str, Any]]):
    instrument_id = serializers.UUIDField()
    base_close = serializers.DecimalField(
        max_digits=24, decimal_places=10, allow_null=True, coerce_to_string=False
    )
    close = serializers.DecimalField(
        max_digits=24, decimal_places=10, allow_null=True, coerce_to_string=False
    )
    currency = serializers.CharField(allow_null=True)
    ticker = serializers.CharField(allow_null=True)
    error = serializers.CharField(allow_null=True)


class PriceFetchResponseSerializer(serializers.Serializer[dict[str, Any]]):
    results = PriceFetchResultSerializer(many=True)


class FundChartPointSerializer(serializers.Serializer[dict[str, Any]]):
    date = serializers.DateField()
    close = serializers.DecimalField(max_digits=24, decimal_places=6, coerce_to_string=False)


class MarketChartPointSerializer(serializers.Serializer[dict[str, Any]]):
    date = serializers.DateField()
    open = serializers.DecimalField(max_digits=24, decimal_places=6, coerce_to_string=False)
    high = serializers.DecimalField(max_digits=24, decimal_places=6, coerce_to_string=False)
    low = serializers.DecimalField(max_digits=24, decimal_places=6, coerce_to_string=False)
    close = serializers.DecimalField(max_digits=24, decimal_places=6, coerce_to_string=False)


class FundChartResponseSerializer(serializers.Serializer[dict[str, Any]]):
    instrument_id = serializers.UUIDField()
    ticker = serializers.CharField()
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    range = serializers.CharField()
    data = FundChartPointSerializer(many=True)  # type: ignore[assignment]


class MarketChartResponseSerializer(serializers.Serializer[dict[str, Any]]):
    instrument_id = serializers.UUIDField()
    ticker = serializers.CharField()
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    range = serializers.CharField()
    data = MarketChartPointSerializer(many=True)  # type: ignore[assignment]


class FxRateResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField(required=False)
    quote_currency = serializers.CharField()
    base_currency = serializers.CharField()
    rate_date = serializers.DateField()
    rate = serializers.DecimalField(max_digits=24, decimal_places=12)
    ok = serializers.BooleanField(required=False)


class FxExposureSourceSerializer(serializers.Serializer[dict[str, Any]]):
    source = serializers.CharField()
    value = serializers.FloatField()
    count = serializers.IntegerField()


class FxExposureCurrencySerializer(serializers.Serializer[dict[str, Any]]):
    currency = serializers.CharField()
    value = serializers.FloatField()
    share = serializers.FloatField()
    is_base = serializers.BooleanField()
    impact_5pct = serializers.FloatField()
    position_count = serializers.IntegerField()
    sources = FxExposureSourceSerializer(many=True)  # type: ignore[assignment]


class FxExposureResponseSerializer(serializers.Serializer[dict[str, Any]]):
    base_currency = serializers.CharField()
    total_value = serializers.FloatField()
    foreign_value = serializers.FloatField()
    foreign_share = serializers.FloatField()
    currencies = FxExposureCurrencySerializer(many=True)  # type: ignore[assignment]
