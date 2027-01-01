"""Built-in workspace section catalog and configuration validation."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class SectionEngine(models.TextChoices):
    BALANCE_ACCOUNTS = "balance_accounts", _("Balance accounts")
    TRADED_PORTFOLIO = "traded_portfolio", _("Traded portfolio")
    CASHFLOW_PROJECTS = "cashflow_projects", _("Cash-flow projects")


class PatrimonyBucket(models.TextChoices):
    LIQUID = "liquid", _("Liquid")
    INVESTED = "invested", _("Invested")


_TERMINOLOGY = {
    SectionEngine.BALANCE_ACCOUNTS: (
        "generic",
        "savings",
        "investment",
        "liquidity",
        "deposits",
        "pension",
    ),
    SectionEngine.TRADED_PORTFOLIO: ("mixed", "funds", "stocks", "etfs", "crypto"),
    SectionEngine.CASHFLOW_PROJECTS: ("projects", "crowdfunding", "crowdlending"),
}
_DEFAULTS: dict[SectionEngine, dict[str, Any]] = {
    SectionEngine.BALANCE_ACCOUNTS: {"allow_contributions": True, "default_subtype": ""},
    SectionEngine.TRADED_PORTFOLIO: {
        "allowed_instrument_kinds": [],
        "enable_transfers": False,
        "enable_splits": False,
        "enable_savebacks": False,
        "exclude_savebacks": False,
        "enable_candlesticks": False,
    },
    SectionEngine.CASHFLOW_PROJECTS: {"default_tax_rate": None},
}
_INSTRUMENT_KINDS = ("fund", "stock", "etf", "crypto")


def validate_section_config(engine: str, config: object) -> dict[str, Any]:
    """Return canonical JSON-compatible configuration for the selected engine."""
    try:
        section_engine = SectionEngine(engine)
    except ValueError:
        raise ValidationError({"engine": _("Unknown section engine")}) from None
    if not isinstance(config, dict):
        raise ValidationError({"config": _("Section configuration must be an object")})

    presets = _TERMINOLOGY[section_engine]
    defaults = {"terminology_preset": presets[0], **_DEFAULTS[section_engine]}
    if config.keys() - defaults.keys():
        raise ValidationError({"config": _("Unknown section configuration key")})
    result = {**defaults, **config}

    if result["terminology_preset"] not in presets:
        raise ValidationError({"config": _("Invalid terminology preset")})
    for key, default in defaults.items():
        if isinstance(default, (bool, str)) and not isinstance(result[key], type(default)):
            raise ValidationError(
                {
                    "config": _("Invalid value type for %(key)s") % {"key": key},
                }
            )

    if section_engine == SectionEngine.TRADED_PORTFOLIO:
        kinds = result["allowed_instrument_kinds"]
        if (
            not isinstance(kinds, list)
            or not kinds
            or any(not isinstance(kind, str) or kind not in _INSTRUMENT_KINDS for kind in kinds)
        ):
            raise ValidationError({"config": _("Select at least one valid instrument kind")})
        result["allowed_instrument_kinds"] = list(dict.fromkeys(kinds))
        if not result["enable_savebacks"]:
            result["exclude_savebacks"] = False
    if section_engine == SectionEngine.CASHFLOW_PROJECTS:
        result["default_tax_rate"] = _normalize_tax_rate(result["default_tax_rate"])
    return result


def _normalize_tax_rate(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, (str, Decimal)):
        try:
            rate = Decimal(value)
        except InvalidOperation:
            pass
        else:
            if rate.is_finite() and 0 <= rate <= 100:
                return str(rate)
    raise ValidationError({"config": _("Default tax rate must be a decimal from 0 to 100")})


@dataclass(frozen=True)
class SectionTemplate:
    engine: SectionEngine
    labels: Mapping[str, str]
    descriptions: Mapping[str, str]
    config: Mapping[str, Any]
    patrimony_bucket: PatrimonyBucket = PatrimonyBucket.INVESTED
    include_in_net_worth: bool = True
    include_in_portfolio: bool = False


def _balance_template(
    en: str,
    es: str,
    description_en: str,
    description_es: str,
    preset: str,
    *,
    bucket: PatrimonyBucket = PatrimonyBucket.INVESTED,
) -> SectionTemplate:
    return SectionTemplate(
        SectionEngine.BALANCE_ACCOUNTS,
        {"en": en, "es-ES": es},
        {"en": description_en, "es-ES": description_es},
        validate_section_config(SectionEngine.BALANCE_ACCOUNTS, {"terminology_preset": preset}),
        patrimony_bucket=bucket,
    )


def _traded_template(
    en: str,
    es: str,
    description_en: str,
    description_es: str,
    preset: str,
    kinds: list[str],
) -> SectionTemplate:
    has_equities = "stock" in kinds or "etf" in kinds
    return SectionTemplate(
        SectionEngine.TRADED_PORTFOLIO,
        {"en": en, "es-ES": es},
        {"en": description_en, "es-ES": description_es},
        validate_section_config(
            SectionEngine.TRADED_PORTFOLIO,
            {
                "terminology_preset": preset,
                "allowed_instrument_kinds": kinds,
                "enable_transfers": "fund" in kinds,
                "enable_splits": has_equities,
                "enable_savebacks": has_equities,
                "enable_candlesticks": has_equities or "crypto" in kinds,
            },
        ),
        include_in_net_worth=False,
        include_in_portfolio=True,
    )


def _project_template(
    en: str,
    es: str,
    description_en: str,
    description_es: str,
    preset: str,
) -> SectionTemplate:
    return SectionTemplate(
        SectionEngine.CASHFLOW_PROJECTS,
        {"en": en, "es-ES": es},
        {"en": description_en, "es-ES": description_es},
        validate_section_config(SectionEngine.CASHFLOW_PROJECTS, {"terminology_preset": preset}),
        include_in_portfolio=True,
    )


SECTION_TEMPLATES = {
    "savings": _balance_template(
        "Savings",
        "Ahorro",
        "Track savings balances.",
        "Registra saldos de ahorro.",
        "savings",
        bucket=PatrimonyBucket.LIQUID,
    ),
    "checking_liquidity": _balance_template(
        "Checking and cash",
        "Cuentas corrientes y efectivo",
        "Track readily available money.",
        "Registra el dinero disponible.",
        "liquidity",
        bucket=PatrimonyBucket.LIQUID,
    ),
    "investment_accounts": _balance_template(
        "Investment accounts",
        "Cuentas de inversión",
        "Track periodic investment balances.",
        "Registra saldos periódicos de inversión.",
        "investment",
    ),
    "deposits": _balance_template(
        "Deposits",
        "Depósitos",
        "Track balances of term deposits.",
        "Registra saldos de depósitos a plazo.",
        "deposits",
    ),
    "pension_plans_balance": _balance_template(
        "Pension plans",
        "Planes de pensiones",
        "Track retirement account balances.",
        "Registra saldos de planes de pensiones.",
        "pension",
    ),
    "funds": _traded_template(
        "Funds",
        "Fondos",
        "Track mutual fund holdings and transfers.",
        "Registra posiciones y traspasos de fondos.",
        "funds",
        ["fund"],
    ),
    "stocks_etfs": _traded_template(
        "Stocks and ETFs",
        "Acciones y ETF",
        "Track listed shares and ETFs.",
        "Registra acciones cotizadas y ETF.",
        "stocks",
        ["stock", "etf"],
    ),
    "stocks_only": _traded_template(
        "Stocks",
        "Acciones",
        "Track listed shares.",
        "Registra acciones cotizadas.",
        "stocks",
        ["stock"],
    ),
    "etfs_only": _traded_template(
        "ETFs",
        "ETF",
        "Track exchange-traded funds.",
        "Registra fondos cotizados.",
        "etfs",
        ["etf"],
    ),
    "crypto": _traded_template(
        "Crypto",
        "Cripto",
        "Track cryptocurrency holdings.",
        "Registra criptomonedas.",
        "crypto",
        ["crypto"],
    ),
    "mixed_portfolio": _traded_template(
        "Mixed portfolio",
        "Cartera mixta",
        "Track funds, shares, ETFs and crypto together.",
        "Registra fondos, acciones, ETF y criptomonedas juntos.",
        "mixed",
        list(_INSTRUMENT_KINDS),
    ),
    "real_estate_crowdfunding": _project_template(
        "Real estate crowdfunding",
        "Crowdfunding inmobiliario",
        "Track property cash flows.",
        "Registra flujos de proyectos inmobiliarios.",
        "crowdfunding",
    ),
    "crowdlending_p2p": _project_template(
        "Peer-to-peer lending",
        "Préstamos entre particulares",
        "Track peer-to-peer loan cash flows.",
        "Registra flujos de préstamos entre particulares.",
        "crowdlending",
    ),
    "fixed_maturity_projects": _project_template(
        "Fixed-maturity projects",
        "Proyectos con vencimiento",
        "Track projects with a maturity date.",
        "Registra proyectos con una fecha de vencimiento.",
        "projects",
    ),
}


@dataclass(frozen=True)
class ClassicSection:
    template_key: str
    slug: str
    summary_source: str


CLASSIC_SECTIONS = {
    "savings": ClassicSection("savings", "savings", "savings"),
    "manual_investment": ClassicSection(
        "investment_accounts", "manual-investment", "manual_investments"
    ),
    "funds": ClassicSection("funds", "funds", "funds"),
    "stocks": ClassicSection("stocks_etfs", "stocks", "stocks"),
    "crypto": ClassicSection("crypto", "crypto", "crypto"),
    "crowdfunding": ClassicSection("real_estate_crowdfunding", "crowdfunding", "crowdfunding"),
}


@dataclass(frozen=True)
class StarterKit:
    labels: Mapping[str, str]
    descriptions: Mapping[str, str]
    template_keys: tuple[str, ...]


STARTER_KITS = {
    "classic": StarterKit(
        {"en": "Classic", "es-ES": "Clásico"},
        {"en": "The original Finanzr sections.", "es-ES": "Las secciones originales de Finanzr."},
        tuple(section.template_key for section in CLASSIC_SECTIONS.values()),
    ),
    "simple_saver": StarterKit(
        {"en": "Simple saver", "es-ES": "Ahorro sencillo"},
        {"en": "Balances for savings and cash.", "es-ES": "Saldos de ahorro y efectivo."},
        ("savings", "checking_liquidity"),
    ),
    "investor": StarterKit(
        {"en": "Investor", "es-ES": "Inversión"},
        {"en": "Separate funds and listed holdings.", "es-ES": "Fondos y valores por separado."},
        ("savings", "funds", "stocks_etfs"),
    ),
    "mixed_investor": StarterKit(
        {"en": "Mixed investor", "es-ES": "Inversión mixta"},
        {
            "en": "Balances, a mixed portfolio and projects.",
            "es-ES": "Saldos, cartera mixta y proyectos.",
        },
        ("savings", "mixed_portfolio", "real_estate_crowdfunding"),
    ),
    "empty": StarterKit(
        {"en": "Empty", "es-ES": "Vacío"},
        {"en": "Start with an empty workspace.", "es-ES": "Empieza con un espacio vacío."},
        (),
    ),
}
