"""Exchange rates between currencies, as declared by journal price directives."""
from __future__ import annotations

from bisect import insort
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .money import Money


class NoPrice(LookupError):
    pass


class PriceDB:
    """Rates such as 'on 2024-01-01, 1 EUR = 1.10 USD'. A lookup uses the latest rate on or before
    the requested date; if only the reverse pair is known, its inverse is used."""

    def __init__(self) -> None:
        self._rates: dict[tuple[str, str], list[tuple[date, Decimal]]] = defaultdict(list)

    def add(self, when: date, base: str, quote: str, rate) -> None:
        rate = Decimal(str(rate))
        if rate <= 0:
            raise ValueError("rate must be positive")
        if base == quote:
            raise ValueError("base and quote currencies must differ")
        insort(self._rates[(base, quote)], (when, rate))

    def __len__(self) -> int:
        return sum(len(v) for v in self._rates.values())

    def _latest(self, base: str, quote: str, as_of: date | None) -> Decimal | None:
        best = None
        for when, rate in self._rates.get((base, quote), []):
            if as_of is None or when <= as_of:
                best = rate
        return best

    def rate(self, base: str, quote: str, as_of: date | None = None) -> Decimal:
        if base == quote:
            return Decimal(1)
        direct = self._latest(base, quote, as_of)
        if direct is not None:
            return direct
        inverse = self._latest(quote, base, as_of)
        if inverse is not None:
            return Decimal(1) / inverse
        raise NoPrice(f"no {base}->{quote} rate on or before {as_of}")

    def convert(self, amount: Money, quote: str, as_of: date | None = None) -> Money:
        if amount.currency == quote:
            return amount
        value = Decimal(amount.cents) / 100 * self.rate(amount.currency, quote, as_of)
        return Money.from_decimal(value, quote)
