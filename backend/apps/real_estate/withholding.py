from __future__ import annotations

from decimal import Decimal, InvalidOperation

from apps.common.models import InstallationSettings
from apps.workspaces.models import WorkspaceSection

from .models import RealEstateInvestment


def section_default_withholding_rate(section: WorkspaceSection | None) -> Decimal | None:
    """Return the section-level default withholding rate when configured."""

    if section is None or not isinstance(section.config, dict):
        return None
    raw = section.config.get("default_tax_rate")
    if raw is None or raw == "":
        return None
    try:
        rate = Decimal(str(raw))
    except InvalidOperation:
        return None
    if not rate.is_finite() or rate < 0 or rate > 100:
        return None
    return rate


def effective_default_withholding_rate(
    investment: RealEstateInvestment,
    default_rate: Decimal | None = None,
) -> Decimal:
    """Return the owning section default or the current installation default."""

    section_rate = section_default_withholding_rate(investment.section)
    if section_rate is not None:
        return section_rate
    return (
        default_rate
        if default_rate is not None
        else InstallationSettings.load().default_crowdfunding_tax_rate
    )


def effective_withholding_rate(
    investment: RealEstateInvestment,
    default_rate: Decimal | None = None,
) -> Decimal:
    """Return the project override, owning section default, or installation default."""

    if investment.tax_rate is not None:
        return investment.tax_rate
    return effective_default_withholding_rate(investment, default_rate)


def net_profit(gross: Decimal, rate: Decimal) -> Decimal:
    """Calculate profit after withholding from a gross amount."""

    if gross <= 0:
        return gross
    return gross * (Decimal("1") - rate / Decimal("100"))
