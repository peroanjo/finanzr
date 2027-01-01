"""Shared API envelopes and serializer base classes."""

from collections.abc import Mapping
from typing import Any, cast

from rest_framework import serializers


class ApiErrorSerializer(serializers.Serializer[dict[str, Any]]):
    error = serializers.CharField(required=False)
    detail = serializers.CharField(required=False)
    code = serializers.CharField(required=False)


# DRF validation errors can be field-keyed, including arrays and nested fields.
API_BAD_REQUEST_SCHEMA = {
    "type": "object",
    "additionalProperties": {
        "anyOf": [
            {"type": "string"},
            {"type": "array", "items": {"anyOf": [{"type": "string"}, {"type": "object"}]}},
            {"type": "object"},
        ]
    },
}


class ApiPayloadSerializer(serializers.Serializer[dict[str, Any]]):
    """Common request fields accepted by legacy-shaped non-transaction endpoints."""

    nombre = serializers.CharField(required=False)
    tipo = serializers.CharField(required=False)
    moneda = serializers.CharField(required=False)
    cuenta_id = serializers.CharField(required=False)
    fecha = serializers.DateField(required=False)
    fecha_operacion = serializers.DateField(required=False)
    fecha_liquidacion = serializers.DateField(required=False)
    importe = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    valor = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    aporte = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    file = serializers.FileField(required=False)


class StrictSerializer(serializers.Serializer[dict[str, Any]]):
    """Serializer base that rejects compatibility-shaped or unknown fields."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise serializers.ValidationError("Expected a JSON object")
        unknown = sorted(set(data) - set(self.fields))
        if unknown:
            raise serializers.ValidationError(
                {"non_field_errors": [f"Unknown field(s): {', '.join(unknown)}"]}
            )
        return cast(dict[str, Any], super().to_internal_value(data))


class FinancialObjectSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.CharField(required=False)
    nombre = serializers.CharField(required=False)
    tipo = serializers.CharField(required=False)
    fecha = serializers.DateField(required=False)
    moneda = serializers.CharField(required=False)
    valor = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    importe = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    aporte = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    tasa = serializers.DecimalField(max_digits=24, decimal_places=12, required=False)


class ApiObjectSerializer(serializers.Serializer[dict[str, Any]]):
    """Typed fields shared by object responses from legacy-compatible views."""

    id = serializers.CharField(required=False)
    account_id = serializers.CharField(required=False)
    nombre = serializers.CharField(required=False)
    fecha = serializers.DateField(required=False)
    moneda = serializers.CharField(required=False)
    moneda_base = serializers.CharField(required=False)
    valor = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    importe = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    total = serializers.DecimalField(max_digits=24, decimal_places=8, required=False)
    error = serializers.CharField(required=False)
    detail = serializers.CharField(required=False)
    ok = serializers.BooleanField(required=False)
    results = serializers.JSONField(required=False)


class ApiListSerializer(ApiObjectSerializer):
    """Typed row schema for collection responses."""


class OkSerializer(serializers.Serializer[dict[str, Any]]):
    ok = serializers.BooleanField()
