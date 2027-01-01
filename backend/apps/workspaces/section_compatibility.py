from __future__ import annotations

from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from finanzr.importers import importers

from .section_templates import SectionEngine, validate_section_config

if TYPE_CHECKING:
    from apps.accounts.models import Account

_IMPORTER_INSTRUMENT_KINDS = {
    "fund_orders": "fund",
    "stock_orders": "stock",
    "crypto_orders": "crypto",
}


def allowed_instrument_kinds(config: object) -> set[str]:
    try:
        normalized = validate_section_config(SectionEngine.TRADED_PORTFOLIO, config)
    except ValidationError as exc:
        raise ValidationError(exc.messages) from exc
    return set(normalized["allowed_instrument_kinds"])


def importer_instrument_kind(slug: str) -> str | None:
    if not slug:
        return None
    try:
        importer = importers.get(slug)
    except KeyError as exc:
        raise ValidationError({"importer_slug": _("The account importer is unavailable")}) from exc
    try:
        return _IMPORTER_INSTRUMENT_KINDS[importer.target]
    except KeyError as exc:
        raise ValidationError(
            {"importer_slug": _("The account importer is incompatible with the section")}
        ) from exc


def validate_traded_account(account: Account, config: object) -> None:
    allowed = allowed_instrument_kinds(config)
    if (
        not account._state.adding
        and account.transactions.exclude(instrument__kind__in=allowed).exists()
    ):
        raise ValidationError(_("The section does not allow every instrument in the account"))
    kind = importer_instrument_kind(account.importer_slug)
    if kind is not None and kind not in allowed:
        raise ValidationError(
            {"importer_slug": _("The account importer is incompatible with the section")}
        )
