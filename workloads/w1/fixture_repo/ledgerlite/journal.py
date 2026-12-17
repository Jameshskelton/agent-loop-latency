"""Plain-text journal format.

    ; comment
    2024-01-05 Coffee with Sam #food #social
        Expenses:Food:Coffee    4.50 USD   ; inline comment
        Assets:Bank:Checking

    P 2024-01-01 EUR 1.10 USD

A price line ('P date base rate quote') declares that 1 base = rate quote from that date on.
A header line is a date followed by a description and optional #tags. Posting lines are
indented; the account and amount are separated by two or more spaces or a tab. One
posting per transaction may omit its amount.
"""
from __future__ import annotations

import re
from decimal import Decimal

from .dates import parse_date
from .ledger import Ledger
from .money import Money
from .transactions import Posting, Transaction, UnbalancedTransaction


class JournalError(ValueError):
    def __init__(self, line_no: int, message: str):
        super().__init__(f"line {line_no}: {message}")
        self.line_no = line_no


_TAG = re.compile(r"#([A-Za-z0-9_-]+)")
_SPLIT = re.compile(r"\t+|\s{2,}")


def _strip_comment(line: str) -> str:
    return line.split(";", 1)[0].rstrip()


def parse(text: str, ledger: Ledger | None = None) -> Ledger:
    ledger = ledger or Ledger()
    current: Transaction | None = None
    header_line = 0

    def finish():
        if current is None:
            return
        try:
            ledger.add(current)
        except (UnbalancedTransaction, ValueError) as e:
            raise JournalError(header_line, str(e)) from None

    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw)
        if not line.strip():
            continue
        if not raw[0].isspace() and line.startswith("P "):
            finish()
            current = None
            parts = line.split()
            if len(parts) != 5:
                raise JournalError(line_no, "price directive must be 'P date base rate quote'")
            try:
                ledger.prices.add(parse_date(parts[1]), parts[2], parts[4], Decimal(parts[3].replace(",", "")))
            except (ValueError, ArithmeticError) as e:
                raise JournalError(line_no, f"bad price directive: {e}") from None
            continue
        if not raw[0].isspace():
            finish()
            head, _, rest = line.partition(" ")
            try:
                when = parse_date(head)
            except ValueError as e:
                raise JournalError(line_no, str(e)) from None
            tags = set(_TAG.findall(rest))
            description = _TAG.sub("", rest).strip()
            current, header_line = Transaction(when, description, [], tags), line_no
        else:
            if current is None:
                raise JournalError(line_no, "posting outside a transaction")
            parts = _SPLIT.split(line.strip(), maxsplit=1)
            amount = None
            if len(parts) == 2 and parts[1].strip():
                try:
                    amount = Money.parse(parts[1])
                except ValueError as e:
                    raise JournalError(line_no, str(e)) from None
            current.postings.append(Posting(parts[0].strip(), amount))
    finish()
    return ledger


def dump(ledger: Ledger) -> str:
    """Write the ledger as journal text that parse() reads back to the same transactions."""
    blocks = []
    for txn in ledger.transactions:
        tags = "".join(f" #{t}" for t in sorted(txn.tags))
        lines = [f"{txn.date.isoformat()} {txn.description}{tags}"]
        width = max(len(p.account) for p in txn.postings)
        for p in txn.postings:
            lines.append(f"    {p.account.ljust(width)}  {p.amount.format()}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")
