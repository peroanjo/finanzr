"""Budget serializers."""

from typing import Any

from rest_framework import serializers


class BudgetRowSerializer(serializers.Serializer[dict[str, Any]]):
    categoria = serializers.CharField(required=True)
    cantidad = serializers.DecimalField(max_digits=24, decimal_places=8, required=True)
    tipo = serializers.CharField(required=True)


class BudgetRequestSerializer(BudgetRowSerializer):
    pass
