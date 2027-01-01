"""Real estate investment and movement serializers."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer

REAL_ESTATE_MOVEMENT_FLOW_TYPES = ("capital_return", "profit")


class RealEstateMovementRequestSerializer(StrictSerializer):
    id = serializers.UUIDField(required=False)
    flow_type = serializers.ChoiceField(choices=REAL_ESTATE_MOVEMENT_FLOW_TYPES)
    effective_date = serializers.DateField(required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=24, decimal_places=8, min_value=Decimal("0"))
    note = serializers.CharField(required=False, allow_blank=True, max_length=240)


class RealEstateRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=True, allow_blank=False, max_length=200)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    status = serializers.ChoiceField(
        choices=("active", "completed", "defaulted", "cancelled"), required=False
    )
    start_date = serializers.DateField(required=True)
    maturity_date = serializers.DateField(required=False, allow_null=True)
    expected_profit = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )
    expected_irr_percent = serializers.DecimalField(max_digits=12, decimal_places=6, required=False)
    expected_term_months = serializers.IntegerField(required=False, min_value=0, max_value=32767)
    origin = serializers.CharField(required=False, allow_blank=True, max_length=160)
    tax_rate = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
    )
    initial_capital = serializers.DecimalField(
        max_digits=24, decimal_places=8, min_value=Decimal("0")
    )
    new_capital = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, min_value=Decimal("0")
    )
    movements = RealEstateMovementRequestSerializer(many=True, required=False)


class RealEstateUpdateRequestSerializer(RealEstateRequestSerializer):
    name = serializers.CharField(required=False, allow_blank=False, max_length=200)
    start_date = serializers.DateField(required=False)
    initial_capital = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, min_value=Decimal("0")
    )


class RealEstateMovementResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    flow_type = serializers.ChoiceField(choices=REAL_ESTATE_MOVEMENT_FLOW_TYPES)
    effective_date = serializers.DateField(allow_null=True)
    amount = serializers.DecimalField(max_digits=24, decimal_places=8, coerce_to_string=False)
    note = serializers.CharField()
    applied_tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, allow_null=True, coerce_to_string=False
    )


class RealEstateResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    platform = serializers.CharField()
    status = serializers.ChoiceField(choices=("active", "completed", "defaulted", "cancelled"))
    initial_capital = serializers.DecimalField(
        max_digits=24, decimal_places=8, coerce_to_string=False
    )
    new_capital = serializers.DecimalField(max_digits=24, decimal_places=8, coerce_to_string=False)
    returned_capital = serializers.DecimalField(
        max_digits=24, decimal_places=8, coerce_to_string=False
    )
    realized_profit = serializers.DecimalField(
        max_digits=24, decimal_places=8, coerce_to_string=False
    )
    net_realized_profit = serializers.DecimalField(
        max_digits=24, decimal_places=8, coerce_to_string=False
    )
    expected_profit = serializers.DecimalField(
        max_digits=24, decimal_places=8, allow_null=True, coerce_to_string=False
    )
    net_expected_profit = serializers.DecimalField(
        max_digits=24, decimal_places=8, coerce_to_string=False
    )
    expected_irr_percent = serializers.DecimalField(
        max_digits=12, decimal_places=6, coerce_to_string=False
    )
    expected_term_months = serializers.IntegerField()
    start_date = serializers.DateField()
    maturity_date = serializers.DateField(allow_null=True)
    return_date = serializers.DateField(allow_null=True)
    movements = RealEstateMovementResponseSerializer(many=True)
    origin = serializers.CharField()
    tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, allow_null=True, coerce_to_string=False
    )
    currency = serializers.CharField()
