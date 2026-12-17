"""Fixed-point money in integer cents."""
from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP


class CurrencyMismatch(ValueError):
    """Raised when combining amounts in different currencies."""


_CURRENCY = re.compile(r"[A-Z]{3}")
_NUMBER = re.compile(r"\d+(\.\d{1,2})?")


class Money:
    __slots__ = ("cents", "currency")

    def __init__(self, cents: int, currency: str = "USD"):
        if not isinstance(cents, int) or isinstance(cents, bool):
            raise TypeError("cents must be an int")
        if not _CURRENCY.fullmatch(currency):
            raise ValueError(f"bad currency code {currency!r}")
        self.cents = cents
        self.currency = currency

    # construction ---------------------------------------------------------
    @classmethod
    def zero(cls, currency: str = "USD") -> "Money":
        return cls(0, currency)

    @classmethod
    def from_decimal(cls, value, currency: str = "USD") -> "Money":
        d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return cls(int(d * 100), currency)

    @classmethod
    def parse(cls, text: str, default_currency: str = "USD") -> "Money":
        """Parse '12.34 USD', 'EUR 5', '-1,234.50', '$7.25' or '(12.50)' (negative)."""
        currency = default_currency
        number = None
        for part in text.replace(",", "").split():
            if _CURRENCY.fullmatch(part):
                currency = part
            elif number is None:
                number = part
            else:
                raise ValueError(f"bad amount {text!r}")
        if number is None:
            raise ValueError(f"no amount in {text!r}")
        negative = False
        if number.startswith("(") and number.endswith(")"):
            negative, number = True, number[1:-1]
        if number.startswith("-"):
            negative, number = not negative, number[1:]
        number = number.lstrip("$")
        if not _NUMBER.fullmatch(number):
            raise ValueError(f"bad amount {text!r}")
        m = cls.from_decimal(Decimal(number), currency)
        return -m if negative else m

    # arithmetic -----------------------------------------------------------
    def _same(self, other: "Money") -> None:
        if not isinstance(other, Money):
            raise TypeError(f"expected Money, got {type(other).__name__}")
        if other.currency != self.currency:
            raise CurrencyMismatch(f"{self.currency} vs {other.currency}")

    def __add__(self, other: "Money") -> "Money":
        self._same(other)
        return Money(self.cents + other.cents, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        self._same(other)
        return Money(self.cents - other.cents, self.currency)

    def __neg__(self) -> "Money":
        return Money(-self.cents, self.currency)

    def __abs__(self) -> "Money":
        return Money(abs(self.cents), self.currency)

    def __mul__(self, factor) -> "Money":
        if isinstance(factor, Money):
            raise TypeError("can't multiply Money by Money")
        d = (Decimal(self.cents) * Decimal(str(factor))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return Money(int(d), self.currency)

    __rmul__ = __mul__

    def allocate(self, parts: int) -> list["Money"]:
        """Split into `parts` amounts that sum exactly to self; earlier parts get the extra cents."""
        if parts <= 0:
            raise ValueError("parts must be positive")
        base, remainder = divmod(abs(self.cents), parts)
        sign = -1 if self.cents < 0 else 1
        return [Money(sign * (base + (1 if i < remainder else 0)), self.currency) for i in range(parts)]

    # comparison -----------------------------------------------------------
    def __eq__(self, other) -> bool:
        return isinstance(other, Money) and (self.cents, self.currency) == (other.cents, other.currency)

    def __lt__(self, other: "Money") -> bool:
        self._same(other)
        return self.cents < other.cents

    def __le__(self, other: "Money") -> bool:
        self._same(other)
        return self.cents <= other.cents

    def __hash__(self) -> int:
        return hash((self.cents, self.currency))

    def is_zero(self) -> bool:
        return self.cents == 0

    # display --------------------------------------------------------------
    def format(self) -> str:
        sign = "-" if self.cents < 0 else ""
        whole, frac = divmod(abs(self.cents), 100)
        return f"{sign}{whole:,}.{frac:02d} {self.currency}"

    __str__ = format

    def __repr__(self) -> str:
        return f"Money({self.cents}, {self.currency!r})"
