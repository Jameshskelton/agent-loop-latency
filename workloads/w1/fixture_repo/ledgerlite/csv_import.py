"""Import bank CSV exports into a ledger."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from .dates import parse_date
from .ledger import Ledger
from .money import Money
from .transactions import Posting, Transaction


@dataclass
class Rule:
    pattern: str          # regular expression, matched case-insensitively against the description
    account: str

    def matches(self, description: str) -> bool:
        return re.search(self.pattern, description, re.IGNORECASE) is not None


@dataclass
class ImportResult:
    added: int = 0
    skipped_duplicates: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)   # (CSV line number, message)


def _normalise(description: str) -> str:
    return " ".join(description.lower().split())


def categorise(description: str, rules: list[Rule], default_account: str) -> str:
    """The first matching rule wins."""
    for rule in rules:
        if rule.matches(description):
            return rule.account
    return default_account


def _row_amount(row: dict, currency: str) -> Money:
    """Either an 'amount' column (deposits positive) or separate 'debit'/'credit' columns
    (debit = money out of the bank account, credit = money in)."""
    if row.get("amount", "").strip():
        return Money.parse(row["amount"], currency)
    debit, credit = (row.get("debit") or "").strip(), (row.get("credit") or "").strip()
    if debit and credit:
        raise ValueError("both debit and credit are set")
    if debit:
        return -abs(Money.parse(debit, currency))
    if credit:
        return abs(Money.parse(credit, currency))
    raise ValueError("no amount")


def import_csv(text: str, ledger: Ledger, bank_account: str, rules: list[Rule] | None = None,
               default_account: str = "Expenses:Uncategorized", currency: str = "USD") -> ImportResult:
    rules = rules or []
    result = ImportResult()
    reader = csv.DictReader(io.StringIO(text))
    fields = {f.strip().lower() for f in (reader.fieldnames or [])}
    if not {"date", "description"} <= fields or not ("amount" in fields or {"debit", "credit"} <= fields):
        raise ValueError("CSV needs date, description and amount (or debit and credit) columns")
    seen = set()
    if bank_account in ledger.chart:
        for txn, p in ledger.postings(bank_account, include_children=False):
            seen.add((txn.date, _normalise(txn.description), p.amount))
    for row in reader:
        line = reader.line_num
        row = {(k or "").strip().lower(): (v or "") for k, v in row.items()}
        try:
            when = parse_date(row["date"])
            amount = _row_amount(row, currency)
        except ValueError as e:
            result.errors.append((line, str(e)))
            continue
        description = row["description"].strip()
        key = (when, _normalise(description), amount)
        if key in seen:
            result.skipped_duplicates += 1
            continue
        seen.add(key)
        account = categorise(description, rules, default_account)
        ledger.add(Transaction(when, description, [Posting(bank_account, amount), Posting(account)],
                               {"imported"}))
        result.added += 1
    return result
