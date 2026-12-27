"""Owner-scoped FX conversions reused during one report or price read."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from uuid import UUID

from apps.market_data.fx import (
    CurrencyConversionError,
    FxConversion,
    normalize_currency,
    rate_to_base,
    read_rates_to_base,
)
from apps.workspaces.models import Workspace


class ReportFx:
    def __init__(self, *, persist: bool = False) -> None:
        self.persist = persist
        self._rates: dict[tuple[UUID, str, str, date], FxConversion | CurrencyConversionError] = {}

    def prefetch(self, requests: Iterable[tuple[Workspace, str, date]]) -> None:
        """Batch the stored lookups for known dates in a read-only report."""
        if self.persist:
            return

        dates_by_pair: dict[tuple[Workspace, str, str], set[date]] = defaultdict(set)
        for owner, currency, rate_date in requests:
            try:
                quote = normalize_currency(currency)
                base = normalize_currency(owner.base_currency)
            except CurrencyConversionError:
                continue
            if (owner.pk, quote, base, rate_date) not in self._rates:
                dates_by_pair[owner, quote, base].add(rate_date)

        for (owner, quote, base), dates in dates_by_pair.items():
            for day, rate in read_rates_to_base(quote, base, dates, workspace=owner).items():
                self._rates[owner.pk, quote, base, day] = rate

    def conversion(self, owner: Workspace, currency: str, rate_date: date) -> FxConversion:
        quote = normalize_currency(currency)
        base = normalize_currency(owner.base_currency)
        key = (owner.pk, quote, base, rate_date)
        if key not in self._rates:
            try:
                self._rates[key] = rate_to_base(
                    quote, base, rate_date, persist=self.persist, workspace=owner
                )
            except CurrencyConversionError as exc:
                self._rates[key] = exc
        result = self._rates[key]
        if isinstance(result, CurrencyConversionError):
            raise result
        return result
