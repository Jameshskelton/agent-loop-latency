"""Monthly budgets per account."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .dates import month_end, parse_date
from .ledger import Ledger
from .money import Money


@dataclass
class VarianceRow:
    account: str
    budget: Money
    actual: Money
    remaining: Money
    over: bool


class Budget:
    def __init__(self, currency: str = "USD") -> None:
        self.currency = currency
        self._amounts: dict[tuple[str, int, int], Money] = {}

    def set(self, account: str, year: int, month: int, amount: Money) -> None:
        if amount.currency != self.currency:
            raise ValueError("budget currency mismatch")
        self._amounts[(account, year, month)] = amount

    def get(self, account: str, year: int, month: int) -> Money:
        return self._amounts.get((account, year, month), Money.zero(self.currency))

    def accounts(self, year: int, month: int) -> list[str]:
        return sorted(a for (a, y, m) in self._amounts if (y, m) == (year, month))

    def variance(self, ledger: Ledger, year: int, month: int) -> list[VarianceRow]:
        """Budget vs actual for every budgeted account in the month. Actuals use the account's
        normal sign, so spending on an expense account is positive. 'over' means actual > budget."""
        start = date(year, month, 1)
        end = month_end(start)
        rows = []
        for account in self.accounts(year, month):
            budget = self.get(account, year, month)
            if account in ledger.chart:
                raw = ledger.change(account, start, end, self.currency)
                actual = raw * ledger.chart.get(account).normal_sign
            else:
                actual = Money.zero(self.currency)
            rows.append(VarianceRow(account, budget, actual, budget - actual, actual.cents > budget.cents))
        return rows


def parse_budget(text: str, currency: str = "USD") -> Budget:
    """Parse a budget file. Each non-blank, non-comment (';') line is

        YYYY-MM  Account:Name  amount

    separated by two or more spaces or tabs. A repeated (month, account) is an error.
    Errors raise ValueError('line N: ...') with 1-based line numbers."""
    import re
    budget = Budget(currency)
    seen = set()
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        parts = re.split(r"\t+|\s{2,}", line)
        if len(parts) != 3:
            raise ValueError(f"line {line_no}: expected 'YYYY-MM  account  amount'")
        month, account, amount_text = (p.strip() for p in parts)
        try:
            first = parse_date(month + "-01")
            amount = Money.parse(amount_text, currency)
        except ValueError as e:
            raise ValueError(f"line {line_no}: {e}") from None
        if amount.currency != currency:
            raise ValueError(f"line {line_no}: budget currency must be {currency}")
        if (month, account) in seen:
            raise ValueError(f"line {line_no}: duplicate budget for {account} in {month}")
        seen.add((month, account))
        budget.set(account, first.year, first.month, amount)
    return budget
