"""Traded transaction serializers."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer

TRANSACTION_OPERATION_TYPES = ("buy", "sell", "transfer_in", "transfer_out")
TRANSACTION_CASH_FLOW_TYPES = ("contribution", "withdrawal", "internal", "none")


class TransactionRequestSerializer(StrictSerializer):
    trade_date = serializers.DateField(required=True)
    settlement_date = serializers.DateField(required=False, allow_null=True)
    operation_type = serializers.ChoiceField(choices=TRANSACTION_OPERATION_TYPES, required=True)
    quantity = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)
    net_amount = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)
    fee = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, default=Decimal("0")
    )
    account_id = serializers.UUIDField(required=True)
    currency = serializers.CharField(required=False, allow_blank=True, max_length=4)
    fx_rate_to_base = serializers.DecimalField(
        max_digits=24, decimal_places=12, required=False, allow_null=True
    )
    fx_rate_date = serializers.DateField(required=False, allow_null=True)
    fx_source = serializers.CharField(required=False, allow_blank=True, max_length=40)
    market = serializers.CharField(required=False, allow_blank=True, max_length=80)


class FundTransactionRequestSerializer(TransactionRequestSerializer):
    isin = serializers.CharField(required=True)
    unit_price = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)


class StockTransactionRequestSerializer(TransactionRequestSerializer):
    isin = serializers.CharField(required=True)
    unit_price = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)
    is_saveback = serializers.BooleanField(required=False)


class CryptoTransactionRequestSerializer(TransactionRequestSerializer):
    symbol = serializers.CharField(required=True)
    unit_price = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)


class FundTransactionUpdateRequestSerializer(FundTransactionRequestSerializer):
    pass


class StockTransactionUpdateRequestSerializer(StockTransactionRequestSerializer):
    pass


class CryptoTransactionUpdateRequestSerializer(CryptoTransactionRequestSerializer):
    pass


class TransactionResponseSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    account_id = serializers.UUIDField()
    account_name = serializers.CharField()
    platform = serializers.CharField()
    asset_name = serializers.CharField()
    trade_date = serializers.DateField()
    settlement_date = serializers.DateField(allow_null=True)
    operation_type = serializers.ChoiceField(choices=TRANSACTION_OPERATION_TYPES)
    cash_flow_type = serializers.ChoiceField(choices=TRANSACTION_CASH_FLOW_TYPES)
    quantity = serializers.FloatField()
    unit_price = serializers.FloatField()
    net_amount = serializers.FloatField()
    fee = serializers.FloatField()
    currency = serializers.CharField()
    base_currency = serializers.CharField()
    base_unit_price = serializers.FloatField(allow_null=True)
    base_net_amount = serializers.FloatField(allow_null=True)
    base_fee = serializers.FloatField(allow_null=True)
    fx_rate_to_base = serializers.FloatField(allow_null=True)
    fx_rate_date = serializers.DateField(allow_null=True)
    fx_source = serializers.CharField()
    market = serializers.CharField()
    provider_operation_type = serializers.CharField(allow_blank=True)


class FundTransactionResponseSerializer(TransactionResponseSerializer):
    isin = serializers.CharField()


class StockTransactionResponseSerializer(TransactionResponseSerializer):
    isin = serializers.CharField()
    is_saveback = serializers.BooleanField()


class CryptoTransactionResponseSerializer(TransactionResponseSerializer):
    symbol = serializers.CharField()
