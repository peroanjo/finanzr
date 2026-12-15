"""Validate canonical and provider identifier sets."""

from typing import Any

from django.utils.translation import gettext_lazy as _


class InstrumentIdentifierError(ValueError):
    def __init__(self, detail: dict[str, list[Any]]) -> None:
        super().__init__(detail)
        self.detail = detail


INSTRUMENT_IDENTIFIER_SCHEMES: dict[str, frozenset[str]] = {
    "fund": frozenset({"isin", "yahoo", "other"}),
    "stock": frozenset({"isin", "yahoo", "other"}),
    "etf": frozenset({"isin", "yahoo", "other"}),
    "crypto": frozenset({"crypto_symbol", "yahoo", "kraken", "other"}),
}
INSTRUMENT_REQUIRED_SCHEME = {
    "fund": "isin",
    "stock": "isin",
    "etf": "isin",
    "crypto": "crypto_symbol",
}


def normalize_instrument_identifier_value(scheme: str, value: str) -> str:
    value = value.strip()
    if scheme in {"isin", "crypto_symbol", "kraken"}:
        return value.upper()
    return value


def validate_instrument_identifiers(
    attrs: dict[str, Any],
    *,
    kind: str | None,
    require_identity: bool,
    allow_fund_blank_yahoo: bool = False,
) -> dict[str, Any]:
    identifiers = attrs.get("identifiers")
    if identifiers is None or kind is None:
        return attrs
    normalized = [
        {
            **item,
            "value": normalize_instrument_identifier_value(item["scheme"], item["value"]),
            "venue": item.get("venue", "").strip(),
        }
        for item in identifiers
    ]
    allowed = INSTRUMENT_IDENTIFIER_SCHEMES.get(kind, frozenset())
    invalid = sorted({item["scheme"] for item in normalized} - allowed)
    if invalid:
        raise InstrumentIdentifierError(
            {
                "identifiers": [
                    _("Identifier scheme(s) are not valid for this instrument kind: %(schemes)s")
                    % {"schemes": ", ".join(invalid)}
                ]
            }
        )
    for item in normalized:
        if not item["value"] and not (
            kind == "fund"
            and item["scheme"] == "yahoo"
            and (allow_fund_blank_yahoo or not require_identity)
        ):
            raise InstrumentIdentifierError(
                {"identifiers": [_("Identifier values cannot be blank")]}
            )
    if len({(item["scheme"], item["venue"]) for item in normalized}) != len(normalized):
        raise InstrumentIdentifierError(
            {"identifiers": [_("Only one identifier per scheme and venue is supported")]}
        )
    primary_counts: dict[str, int] = {}
    for item in normalized:
        if item["is_primary"]:
            primary_counts[item["scheme"]] = primary_counts.get(item["scheme"], 0) + 1
    if any(count > 1 for count in primary_counts.values()):
        raise InstrumentIdentifierError(
            {"identifiers": [_("Only one primary identifier per scheme is supported")]}
        )
    required = INSTRUMENT_REQUIRED_SCHEME.get(kind)
    if require_identity and required:
        canonical = [
            item
            for item in normalized
            if item["scheme"] == required and item["venue"] == "" and item["value"]
        ]
        if len(canonical) != 1:
            raise InstrumentIdentifierError(
                {
                    "identifiers": [
                        _(
                            "Exactly one canonical %(scheme)s identifier at the "
                            "default venue is required"
                        )
                        % {"scheme": required}
                    ]
                }
            )
    attrs["identifiers"] = normalized
    return attrs
