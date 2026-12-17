"""The ledger: an ordered list of balanced transactions plus a chart of accounts."""
from __future__ import annotations

from datetime import date
from typing import Iterator

from .accounts import Chart, UnknownAccount
from .money import Money
from .prices import PriceDB
from .transactions import Posting, Transaction


class Ledger:
    def __init__(self, chart: Chart | None = None) -> None:
        self.chart = chart or Chart()
        self.transactions: list[Transaction] = []
        self.prices = PriceDB()

    def add(self, txn: Transaction, auto_open: bool = True) -> Transaction:
        txn.balance()
        for name in txn.accounts():
            if name not in self.chart:
                if not auto_open:
                    raise UnknownAccount(name)
                self.chart.open(name)
        # keep transactions sorted by date; same-date transactions stay in insertion order
        i = len(self.transactions)
        while i > 0 and self.transactions[i - 1].date > txn.date:
            i -= 1
        self.transactions.insert(i, txn)
        return txn

    def postings(self, account: str | None = None, start: date | None = None, end: date | None = None,
                 tag: str | None = None, include_children: bool = True) -> Iterator[tuple[Transaction, Posting]]:
        """Postings matching the filters. start and end are both inclusive."""
        names = None
        if account is not None:
            if account not in self.chart:
                raise UnknownAccount(account)
            names = set(self.chart.descendants(account)) if include_children else {account}
        for txn in self.transactions:
            if start is not None and txn.date < start:
                continue
            if end is not None and txn.date > end:
                continue
            if tag is not None and tag not in txn.tags:
                continue
            for p in txn.postings:
                if names is None or p.account in names:
                    yield txn, p

    def balance(self, account: str, as_of: date | None = None, currency: str = "USD",
                include_children: bool = True) -> Money:
        """Raw balance (debits positive) up to and including as_of."""
        total = Money.zero(currency)
        for _, p in self.postings(account, end=as_of, include_children=include_children):
            if p.amount.currency == currency:
                total = total + p.amount
        return total

    def change(self, account: str, start: date, end: date, currency: str = "USD") -> Money:
        """Raw movement on an account (and its children) between start and end inclusive."""
        total = Money.zero(currency)
        for _, p in self.postings(account, start=start, end=end):
            if p.amount.currency == currency:
                total = total + p.amount
        return total

    def balance_converted(self, account: str, target: str, as_of: date | None = None) -> Money:
        """Balance across all currencies, each currency's total converted to `target` at the
        latest rate on or before as_of (see PriceDB)."""
        per_currency: dict[str, int] = {}
        for _, p in self.postings(account, end=as_of):
            per_currency[p.amount.currency] = per_currency.get(p.amount.currency, 0) + p.amount.cents
        total = Money.zero(target)
        for currency, cents in sorted(per_currency.items()):
            total = total + self.prices.convert(Money(cents, currency), target, as_of)
        return total

    def trial_balance(self, as_of: date | None = None, currency: str = "USD") -> dict[str, Money]:
        """Non-zero balances of leaf accounts. The values always sum to zero."""
        out = {}
        for name in self.chart.names():
            if self.chart.is_leaf(name):
                b = self.balance(name, as_of, currency, include_children=False)
                if not b.is_zero():
                    out[name] = b
        return out

    def register(self, account: str, currency: str = "USD") -> list[tuple[date, str, Money, Money]]:
        """(date, description, amount, running balance) for each posting, in date order."""
        rows, running = [], Money.zero(currency)
        for txn, p in self.postings(account):
            if p.amount.currency != currency:
                continue
            running = running + p.amount
            rows.append((txn.date, txn.description, p.amount, running))
        return rows
