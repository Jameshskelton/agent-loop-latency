"""Transactions and postings."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from .money import Money


class UnbalancedTransaction(ValueError):
    pass


@dataclass
class Posting:
    account: str
    amount: Money | None = None


@dataclass
class Transaction:
    date: date
    description: str
    postings: list[Posting]
    tags: set[str] = field(default_factory=set)

    def balance(self) -> None:
        """Fill in at most one missing amount, then check every currency sums to zero."""
        if len(self.postings) < 2:
            raise UnbalancedTransaction("a transaction needs at least two postings")
        missing = [p for p in self.postings if p.amount is None]
        if len(missing) > 1:
            raise UnbalancedTransaction("only one posting may omit its amount")
        totals: dict[str, int] = defaultdict(int)
        for p in self.postings:
            if p.amount is not None:
                totals[p.amount.currency] += p.amount.cents
        if missing:
            nonzero = {c: v for c, v in totals.items() if v}
            if len(nonzero) > 1:
                raise UnbalancedTransaction("can't infer a missing amount across several currencies")
            currency, cents = next(iter(nonzero.items()), (next(iter(totals), "USD"), 0))
            missing[0].amount = Money(-cents, currency)
            totals[currency] -= cents
        bad = {c: v for c, v in totals.items() if v}
        if bad:
            detail = ", ".join(f"{Money(v, c)}" for c, v in sorted(bad.items()))
            raise UnbalancedTransaction(f"{self.description!r} does not balance: off by {detail}")

    def accounts(self) -> list[str]:
        return [p.account for p in self.postings]
