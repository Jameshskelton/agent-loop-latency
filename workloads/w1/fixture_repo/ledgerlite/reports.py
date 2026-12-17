"""Financial reports."""
from __future__ import annotations

from datetime import date

from .dates import add_months, month_end, months_between
from .ledger import Ledger
from .money import Money


def _leaf_changes(ledger: Ledger, root: str, start: date, end: date, currency: str) -> dict[str, Money]:
    out = {}
    if root not in ledger.chart:
        return out
    for name in ledger.chart.descendants(root):
        if ledger.chart.is_leaf(name):
            raw = sum((p.amount.cents for _, p in ledger.postings(name, start, end, include_children=False)
                       if p.amount.currency == currency), 0)
            if raw:
                out[name] = Money(raw * ledger.chart.get(name).normal_sign, currency)
    return out


def income_statement(ledger: Ledger, start: date, end: date, currency: str = "USD") -> dict:
    """Income and expenses between start and end (inclusive), both shown as positive numbers."""
    income = _leaf_changes(ledger, "Income", start, end, currency)
    expenses = _leaf_changes(ledger, "Expenses", start, end, currency)
    total_income = sum(income.values(), Money.zero(currency))
    total_expenses = sum(expenses.values(), Money.zero(currency))
    return {"income": income, "expenses": expenses, "total_income": total_income,
            "total_expenses": total_expenses, "net": total_income - total_expenses}


def balance_sheet(ledger: Ledger, as_of: date, currency: str = "USD") -> dict:
    """Assets, liabilities and equity at as_of, with retained earnings (all net income to date)
    shown under equity, so assets == liabilities + equity."""
    def section(root):
        out = {}
        if root in ledger.chart:
            for name in ledger.chart.descendants(root):
                if ledger.chart.is_leaf(name):
                    b = ledger.balance(name, as_of, currency, include_children=False)
                    if not b.is_zero():
                        out[name] = b * ledger.chart.get(name).normal_sign
        return out

    assets, liabilities, equity = section("Assets"), section("Liabilities"), section("Equity")
    first = ledger.transactions[0].date if ledger.transactions else as_of
    retained = income_statement(ledger, first, as_of, currency)["net"]
    if not retained.is_zero():
        equity["Equity:Retained Earnings"] = equity.get("Equity:Retained Earnings", Money.zero(currency)) + retained
    total = lambda d: sum(d.values(), Money.zero(currency))
    return {"assets": assets, "liabilities": liabilities, "equity": equity,
            "total_assets": total(assets), "total_liabilities": total(liabilities),
            "total_equity": total(equity),
            "balanced": total(assets) == total(liabilities) + total(equity)}


def monthly_summary(ledger: Ledger, start: date, end: date, root: str = "Expenses",
                    currency: str = "USD") -> list[tuple[str, Money]]:
    """('YYYY-MM', total) for every month from start to end, in the root account's normal sign.
    Months with no activity are included with a zero total."""
    rows = []
    sign = ledger.chart.get(root).normal_sign if root in ledger.chart else 1
    for year, month in months_between(start, end):
        m_start = max(start, date(year, month, 1))
        m_end = min(end, month_end(date(year, month, 1)))
        raw = ledger.change(root, m_start, m_end, currency) if root in ledger.chart else Money.zero(currency)
        rows.append((f"{year:04d}-{month:02d}", raw * sign))
    return rows


def format_table(headers: list[str], rows: list[list[object]]) -> str:
    """Plain-text table. Money and numbers are right-aligned, everything else left-aligned.
    Each column is as wide as its widest cell (header included)."""
    cells = [[str(c) for c in headers]] + [[c.format() if isinstance(c, Money) else str(c) for c in r] for r in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]
    numeric = [any(isinstance(r[i], (Money, int, float)) for r in rows) for i in range(len(headers))]

    def fmt(row):
        return "  ".join(c.rjust(w) if num else c.ljust(w) for c, w, num in zip(row, widths, numeric)).rstrip()

    out = [fmt(cells[0]), "  ".join("-" * w for w in widths)]
    out += [fmt(r) for r in cells[1:]]
    return "\n".join(out)


def register_csv(rows: list[tuple]) -> str:
    """CSV for Ledger.register() rows: header date,description,amount,currency,balance; amounts are
    plain decimals with a '.' and no thousands separators (e.g. -1400.00)."""
    import csv
    import io

    def plain(m: Money) -> str:
        sign = "-" if m.cents < 0 else ""
        whole, frac = divmod(abs(m.cents), 100)
        return f"{sign}{whole}.{frac:02d}"

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["date", "description", "amount", "currency", "balance"])
    for when, description, amount, running in rows:
        w.writerow([when.isoformat(), description, plain(amount), amount.currency, plain(running)])
    return buf.getvalue()
