"""Financial account and account snapshot serializers."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer


class TradedAccountRequestSerializer(StrictSerializer):
    """Native request contract shared by fund, stock, and crypto accounts."""

    name = serializers.CharField(required=True, allow_blank=False, max_length=160)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    type = serializers.CharField(required=False, allow_blank=True, max_length=80)
    currency = serializers.CharField(required=False, allow_blank=False, max_length=3)
    importer_slug = serializers.CharField(required=False, allow_blank=True, max_length=80)


class TradedAccountUpdateRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=False, allow_blank=False, max_length=160)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    type = serializers.CharField(required=False, allow_blank=True, max_length=80)
    currency = serializers.CharField(required=False, allow_blank=False, max_length=3)
    importer_slug = serializers.CharField(required=False, allow_blank=True, max_length=80)


class SavingsAccountRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=True, allow_blank=False, max_length=160)
    bank = serializers.CharField(required=False, allow_blank=True, max_length=160)
    type = serializers.CharField(required=False, allow_blank=True, max_length=80)
    currency = serializers.CharField(required=False, allow_blank=False, max_length=3)


class SavingsAccountUpdateRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=False, allow_blank=False, max_length=160)
    bank = serializers.CharField(required=False, allow_blank=True, max_length=160)
    type = serializers.CharField(required=False, allow_blank=True, max_length=80)
    currency = serializers.CharField(required=False, allow_blank=False, max_length=3)


class NativeSavingsSnapshotRequestSerializer(StrictSerializer):
    account_id = serializers.UUIDField(required=True)
    date = serializers.DateField(required=True)
    balance = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)
    contribution = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, default=Decimal("0")
    )
    interest = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, default=Decimal("0")
    )


class NativeSavingsAccountResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    bank = serializers.CharField()
    type = serializers.CharField()
    currency = serializers.CharField()
    workspace_id = serializers.UUIDField()
    workspace_name = serializers.CharField(
        allow_blank=True,
        help_text=(
            "Owner display name for a personal or legacy Personal workspace, "
            "or the shared workspace name."
        ),
    )


class NativeSavingsSnapshotResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    account_id = serializers.UUIDField()
    date = serializers.DateField()
    balance = serializers.FloatField()
    balance_original = serializers.FloatField()
    contribution = serializers.FloatField()
    contribution_original = serializers.FloatField()
    interest = serializers.FloatField()
    interest_original = serializers.FloatField()
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    exchange_rate = serializers.FloatField()
    exchange_rate_date = serializers.DateField()
    exchange_rate_source = serializers.CharField()


class InvestmentAccountRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=True, allow_blank=False, max_length=160)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    type = serializers.CharField(required=False, allow_blank=True, max_length=80)
    currency = serializers.CharField(required=False, allow_blank=False, max_length=3)


class InvestmentAccountUpdateRequestSerializer(StrictSerializer):
    name = serializers.CharField(required=False, allow_blank=False, max_length=160)
    platform = serializers.CharField(required=False, allow_blank=True, max_length=160)
    type = serializers.CharField(required=False, allow_blank=True, max_length=80)
    currency = serializers.CharField(required=False, allow_blank=False, max_length=3)


class NativeInvestmentSnapshotRequestSerializer(StrictSerializer):
    account_id = serializers.UUIDField(required=True)
    date = serializers.DateField(required=True)
    value = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)
    contribution = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, default=Decimal("0")
    )
    interest = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)


class NativeInvestmentAccountResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    platform = serializers.CharField()
    type = serializers.CharField()
    currency = serializers.CharField()
    workspace_id = serializers.UUIDField()
    workspace_name = serializers.CharField(
        allow_blank=True,
        help_text=(
            "Owner display name for a personal or legacy Personal workspace, "
            "or the shared workspace name."
        ),
    )


class NativeInvestmentSnapshotResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    account_id = serializers.UUIDField()
    date = serializers.DateField()
    value = serializers.FloatField()
    value_original = serializers.FloatField()
    contribution = serializers.FloatField()
    contribution_original = serializers.FloatField()
    interest = serializers.FloatField()
    interest_original = serializers.FloatField()
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    exchange_rate = serializers.FloatField()
    exchange_rate_date = serializers.DateField()
    exchange_rate_source = serializers.CharField()


class AccountResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    name = serializers.CharField()
    platform = serializers.CharField()
    type = serializers.CharField()
    currency = serializers.CharField()
    importer_slug = serializers.CharField()
    importer_name = serializers.CharField()
