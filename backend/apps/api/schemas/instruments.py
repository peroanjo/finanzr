"""Instrument and instrument identifier serializers."""

from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.api.schemas.common import StrictSerializer
from apps.market_data.identifier_validation import (
    InstrumentIdentifierError,
    validate_instrument_identifiers,
)


class InstrumentIdentifierRequestSerializer(StrictSerializer):
    """Native identifier input; the route supplies the instrument kind."""

    scheme = serializers.ChoiceField(choices=("isin", "yahoo", "crypto_symbol", "kraken", "other"))
    # Blank is only meaningful for a fund update, where it explicitly clears
    # the selected Yahoo ticker. The contextual validator rejects it for all
    # other operations and schemes.
    value = serializers.CharField(required=True, allow_blank=True, max_length=120)
    venue = serializers.CharField(required=False, allow_blank=True, max_length=40, default="")
    is_primary = serializers.BooleanField(required=False, default=False)


class InstrumentRequestSerializer(StrictSerializer):
    """Strict native instrument create fields.

    Identifiers are deliberately explicit so the API can validate the
    required identity scheme for the route's kind without exposing storage
    metadata or the historical Spanish field names.
    """

    name = serializers.CharField(required=True, allow_blank=False, max_length=240)
    quote_currency = serializers.CharField(required=False, default="EUR", max_length=3)
    identifiers = InstrumentIdentifierRequestSerializer(many=True, required=True, allow_empty=False)
    asset_class = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=80
    )
    subtype = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=120
    )
    is_active = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        name = attrs.get("name")
        if name is not None:
            attrs["name"] = name.strip()
            if not attrs["name"]:
                raise serializers.ValidationError({"name": [_("This field may not be blank.")]})
        try:
            return validate_instrument_identifiers(
                attrs, kind=self.context.get("instrument_kind"), require_identity=True
            )
        except InstrumentIdentifierError as exc:
            raise serializers.ValidationError(exc.detail) from exc


class InstrumentUpdateRequestSerializer(StrictSerializer):
    """Strict native instrument update fields addressed by UUID."""

    name = serializers.CharField(required=False, allow_blank=False, max_length=240)
    quote_currency = serializers.CharField(required=False, max_length=3)
    identifiers = InstrumentIdentifierRequestSerializer(
        many=True, required=False, allow_empty=False
    )
    asset_class = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=80
    )
    subtype = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=120
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        name = attrs.get("name")
        if name is not None:
            attrs["name"] = name.strip()
            if not attrs["name"]:
                raise serializers.ValidationError({"name": [_("This field may not be blank.")]})
        try:
            return validate_instrument_identifiers(
                attrs, kind=self.context.get("instrument_kind"), require_identity=False
            )
        except InstrumentIdentifierError as exc:
            raise serializers.ValidationError(exc.detail) from exc


# Keep kind-specific names for the explicit OpenAPI mapper.  Validation of
# identifier schemes is performed at the view boundary because the kind comes
# from the collection route, not from the request body.
class IsinInstrumentRequestSerializer(InstrumentRequestSerializer):
    pass


class CryptoInstrumentRequestSerializer(InstrumentRequestSerializer):
    pass


class InstrumentIdentifierResponseSerializer(serializers.Serializer[dict[str, Any]]):
    scheme = serializers.ChoiceField(choices=("isin", "yahoo", "crypto_symbol", "kraken", "other"))
    value = serializers.CharField()
    venue = serializers.CharField()
    is_primary = serializers.BooleanField()


class InstrumentSerializer(serializers.Serializer[dict[str, Any]]):
    id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=("fund", "stock", "etf", "crypto"))
    name = serializers.CharField()
    quote_currency = serializers.CharField()
    identifiers = InstrumentIdentifierResponseSerializer(many=True)
    asset_class = serializers.CharField(allow_null=True)
    subtype = serializers.CharField(allow_null=True)
    is_active = serializers.BooleanField()
