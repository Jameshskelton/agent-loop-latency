"""W1 task suite: 30 tasks against the ledgerlite fixture repo.

The fixture repo is the reference solution. Each *issue* is a set of edits ("ops") that breaks
the repo (injects a bug or removes a feature), the issue text the agent sees, and a hidden
verification test that passes on the fixture repo and fails once the ops are applied.

Every task carries three to five issues (revision 2, after Checkpoint 1 showed 5-13 turns for
two-issue tasks), so that the suite reaches the design's 15-40 turn target and at least half the
tasks can reach turn 30 (checked in the pilot). Eight issues are multi-file features (U26-U33).
scripts/validate_w1_tasks.py checks every issue and task.
"""
from __future__ import annotations

from pathlib import Path

_FIXTURE = Path(__file__).resolve().parent / "fixture_repo"


def _cut(rel: str, start: str, end: str | None = None) -> str:
    """Exact text of a fixture file from `start` up to (not including) `end`, or to end of file."""
    text = (_FIXTURE / rel).read_text()
    i = text.index(start)
    j = text.index(end, i) if end is not None else len(text)
    return text[i:j]

VERIFY_HEADER = '''import contextlib
import io
import os
import tempfile
import unittest
from datetime import date

from ledgerlite import Ledger, Money, Posting, Transaction, UnbalancedTransaction
from ledgerlite import journal, reports
from ledgerlite.accounts import Chart, UnknownAccount
from ledgerlite.budget import Budget
from ledgerlite.csv_import import Rule, categorise, import_csv
from ledgerlite.dates import add_months, month_end, months_between, parse_date


def txn(d, desc, *postings, tags=()):
    return Transaction(d, desc, [Posting(a, m) for a, m in postings], set(tags))


SAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "sample.journal")


def sample():
    with open(SAMPLE) as f:
        return journal.parse(f.read())
'''

ISSUES: dict[str, dict] = {
    "U01": {
        "issue": "Money.from_decimal rounds some half-cent values the wrong way: from_decimal('2.665') gives 2.66 USD instead of 2.67 USD. Amounts should round half away from zero to the nearest cent (2.665 -> 2.67, -2.665 -> -2.67).",
        "ops": [("ledgerlite/money.py", "from decimal import Decimal, ROUND_HALF_UP\n", "from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP\n"),
                ("ledgerlite/money.py", 'd = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)', 'd = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)')],
        "verify": '''class U01(unittest.TestCase):
    def test_half_up(self):
        self.assertEqual(Money.from_decimal("2.665"), Money(267))
        self.assertEqual(Money.from_decimal("-2.665"), Money(-267))
        self.assertEqual(Money.from_decimal("1.005"), Money(101))
''',
    },
    "U02": {
        "issue": "Bank exports write negative amounts in parentheses, e.g. (12.50). Money.parse rejects them with ValueError. Money.parse should accept accounting-style parentheses as a negative amount, including with thousands separators and a currency code, e.g. '(1,200.00) EUR'.",
        "ops": [("ledgerlite/money.py", '        if number.startswith("(") and number.endswith(")"):\n            negative, number = True, number[1:-1]\n', "")],
        "verify": '''class U02(unittest.TestCase):
    def test_parentheses(self):
        self.assertEqual(Money.parse("(12.50)"), Money(-1250))
        self.assertEqual(Money.parse("(1,200.00) EUR"), Money(-120000, "EUR"))
        self.assertEqual(Money.parse("12.50"), Money(1250))
''',
    },
    "U03": {
        "issue": "Negative amounts print wrongly: Money(-50).format() shows '--1.50 USD' when it should be '-0.50 USD'. Negative balances in the CLI balance output have the same problem.",
        "ops": [("ledgerlite/money.py", "whole, frac = divmod(abs(self.cents), 100)", "whole, frac = divmod(self.cents, 100)")],
        "verify": '''class U03(unittest.TestCase):
    def test_negative_format(self):
        self.assertEqual(Money(-50).format(), "-0.50 USD")
        self.assertEqual(Money(-123456).format(), "-1,234.56 USD")
        self.assertEqual(Money(5).format(), "0.05 USD")
''',
    },
    "U04": {
        "issue": "Money.allocate puts all leftover cents on the last part: Money(100).allocate(3) returns [33, 33, 34] cents, but earlier parts should get the extra cents: [34, 33, 33]. Negative amounts should mirror this, and the parts must always sum to the original amount.",
        "ops": [("ledgerlite/money.py", "(1 if i < remainder else 0)", "(remainder if i == parts - 1 else 0)")],
        "verify": '''class U04(unittest.TestCase):
    def test_allocate(self):
        self.assertEqual([m.cents for m in Money(100).allocate(3)], [34, 33, 33])
        self.assertEqual([m.cents for m in Money(-100).allocate(3)], [-34, -33, -33])
        self.assertEqual([m.cents for m in Money(3).allocate(5)], [1, 1, 1, 0, 0])
''',
    },
    "U05": {
        "issue": "add_months crashes near the end of a month: add_months(date(2024, 1, 31), 1) raises ValueError ('day is out of range for month'). It should clamp to the last day of the target month (2024-02-29). Negative offsets should behave the same way.",
        "ops": [("ledgerlite/dates.py", "    day = min(d.day, calendar.monthrange(year, month)[1])\n    return date(year, month, day)", "    return date(year, month, d.day)")],
        "verify": '''class U05(unittest.TestCase):
    def test_clamp(self):
        self.assertEqual(add_months(date(2024, 1, 31), 1), date(2024, 2, 29))
        self.assertEqual(add_months(date(2023, 1, 31), 1), date(2023, 2, 28))
        self.assertEqual(add_months(date(2024, 3, 31), -1), date(2024, 2, 29))
        self.assertEqual(add_months(date(2024, 12, 31), 2), date(2025, 2, 28))
''',
    },
    "U06": {
        "issue": "parse_date reads DD/MM/YYYY dates as month/day: '09/03/2024' becomes 3 September instead of 9 March, and '31/01/2024' fails. Our bank's CSV exports use DD/MM/YYYY, so imported transactions get the wrong dates.",
        "ops": [("ledgerlite/dates.py", "d, mo, y = (int(g) for g in m.groups())", "mo, d, y = (int(g) for g in m.groups())")],
        "verify": '''class U06(unittest.TestCase):
    def test_dmy(self):
        self.assertEqual(parse_date("09/03/2024"), date(2024, 3, 9))
        self.assertEqual(parse_date("31/01/2024"), date(2024, 1, 31))
        self.assertEqual(parse_date("1/2/2024"), date(2024, 2, 1))
''',
    },
    "U07": {
        "issue": "Spending on the 31st of a month is missing from budget variance reports, and in leap years February loses the 29th. For example, a 20.00 USD expense dated 2024-01-31 doesn't count toward January's budget.",
        "ops": [("ledgerlite/dates.py", "    return d.replace(day=calendar.monthrange(d.year, d.month)[1])", "    return d.replace(day=30 if d.month != 2 else 28)")],
        "verify": '''class U07(unittest.TestCase):
    def test_month_end(self):
        self.assertEqual(month_end(date(2024, 1, 15)), date(2024, 1, 31))
        self.assertEqual(month_end(date(2024, 2, 10)), date(2024, 2, 29))
        self.assertEqual(month_end(date(2023, 4, 1)), date(2023, 4, 30))

    def test_budget_counts_31st(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 31), "Late", ("Expenses:Food", Money(2000)), ("Assets:Bank", None)))
        b = Budget()
        b.set("Expenses:Food", 2024, 1, Money(5000))
        self.assertEqual(b.variance(l, 2024, 1)[0].actual, Money(2000))
''',
    },
    "U08": {
        "issue": "Asking for the balance of a parent account fails: after adding a transaction on Expenses:Food:Coffee, ledger.balance('Expenses') raises UnknownAccount, and the CLI balance command no longer shows parent rows. Opening an account should also open any missing parent accounts.",
        "ops": [("ledgerlite/accounts.py", '        for i in range(1, len(parts) + 1):\n            path = ":".join(parts[:i])\n            if path not in self._accounts:\n                self._accounts[path] = Account(path, ROOTS[root])\n', "        if name not in self._accounts:\n            self._accounts[name] = Account(name, ROOTS[root])\n")],
        "verify": '''class U08(unittest.TestCase):
    def test_parents_opened(self):
        c = Chart()
        c.open("Assets:Bank:Checking")
        self.assertIn("Assets:Bank", c)
        self.assertIn("Assets", c)
        self.assertEqual(c.children("Assets"), ["Assets:Bank"])

    def test_rollup(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 5), "Coffee", ("Expenses:Food:Coffee", Money(450)), ("Assets:Bank", None)))
        self.assertEqual(l.balance("Expenses"), Money(450))
''',
    },
    "U09": {
        "issue": "Balances include unrelated accounts whose names merely start with the same text. With Assets:Bank and Assets:Banking Reserve both open, ledger.balance('Assets:Bank') includes the reserve account's postings. Only the account itself and the accounts below it (separated by ':') should count.",
        "ops": [("ledgerlite/accounts.py", '        prefix = name + ":"\n        return sorted(n for n in self._accounts if n == name or n.startswith(prefix))', "        return sorted(n for n in self._accounts if n.startswith(name))")],
        "verify": '''class U09(unittest.TestCase):
    def test_prefix(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 1), "A", ("Assets:Bank", Money(1000)), ("Equity:Open", None)))
        l.add(txn(date(2024, 1, 2), "B", ("Assets:Banking Reserve", Money(500)), ("Equity:Open", None)))
        l.add(txn(date(2024, 1, 3), "C", ("Assets:Bank:Savings", Money(200)), ("Equity:Open", None)))
        self.assertEqual(l.balance("Assets:Bank"), Money(1200))
        self.assertEqual(l.chart.descendants("Assets:Bank"), ["Assets:Bank", "Assets:Bank:Savings"])
''',
    },
    "U10": {
        "issue": "A transaction in which two postings both omit their amount is accepted by Ledger.add, and later crashes with AttributeError: 'NoneType' object has no attribute 'currency' when you ask for a balance. It should be rejected up front with UnbalancedTransaction; in a journal file, journal.parse should report it as a JournalError carrying the line number of the transaction's header line.",
        "ops": [("ledgerlite/transactions.py", '        if len(missing) > 1:\n            raise UnbalancedTransaction("only one posting may omit its amount")\n', "")],
        "verify": '''class U10(unittest.TestCase):
    def test_two_missing(self):
        with self.assertRaises(UnbalancedTransaction):
            Ledger().add(txn(date(2024, 1, 1), "X", ("Expenses:A", Money(100)), ("Assets:B", None), ("Assets:C", None)))

    def test_journal_line(self):
        text = "2024-01-01 Ok\\n    Expenses:A  1.00 USD\\n    Assets:B\\n\\n2024-01-02 Bad\\n    Expenses:A  1.00 USD\\n    Assets:B\\n    Assets:C\\n"
        with self.assertRaises(journal.JournalError) as cm:
            journal.parse(text)
        self.assertEqual(cm.exception.line_no, 5)
''',
    },
    "U11": {
        "issue": "Ledger.add accepts transactions that only balance if you ignore currency: +10.00 USD against -10.00 EUR is accepted. Each currency in a transaction must balance on its own.",
        "ops": [("ledgerlite/transactions.py", "        bad = {c: v for c, v in totals.items() if v}\n        if bad:", "        bad = {c: v for c, v in totals.items() if v}\n        if sum(bad.values()):")],
        "verify": '''class U11(unittest.TestCase):
    def test_per_currency(self):
        with self.assertRaises(UnbalancedTransaction):
            Ledger().add(txn(date(2024, 1, 1), "FX", ("Assets:USD", Money(1000, "USD")), ("Assets:EUR", Money(-1000, "EUR"))))

    def test_two_currencies_each_balanced(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 1), "Both", ("Assets:USD", Money(1000, "USD")), ("Equity:Open", Money(-1000, "USD")),
                  ("Assets:EUR", Money(500, "EUR")), ("Equity:Open", Money(-500, "EUR"))))
        self.assertEqual(l.balance("Assets:EUR", currency="EUR"), Money(500, "EUR"))
''',
    },
    "U12": {
        "issue": "Date filters are off by one: ledger.balance('Assets:Bank', as_of=date(2024, 1, 5)) doesn't include a transaction dated 2024-01-05. End dates are meant to be inclusive everywhere (balances, income statements, monthly summaries).",
        "ops": [("ledgerlite/ledger.py", "if end is not None and txn.date > end:", "if end is not None and txn.date >= end:")],
        "verify": '''class U12(unittest.TestCase):
    def test_inclusive(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 5), "Pay", ("Assets:Bank", Money(1000)), ("Income:Salary", None)))
        self.assertEqual(l.balance("Assets:Bank", as_of=date(2024, 1, 5)), Money(1000))
        r = reports.income_statement(l, date(2024, 1, 1), date(2024, 1, 5))
        self.assertEqual(r["total_income"], Money(1000))
''',
    },
    "U13": {
        "issue": "When transactions are added out of date order (for example when importing older bank transactions), the register lists them in insertion order and its running balance is wrong. Transactions must be kept in date order; transactions on the same date keep the order in which they were added.",
        "ops": [("ledgerlite/ledger.py", "        i = len(self.transactions)\n        while i > 0 and self.transactions[i - 1].date > txn.date:\n            i -= 1\n        self.transactions.insert(i, txn)", "        self.transactions.append(txn)")],
        "verify": '''class U13(unittest.TestCase):
    def test_sorted_register(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 10), "Later", ("Assets:Bank", Money(-300)), ("Expenses:X", None)))
        l.add(txn(date(2024, 1, 1), "Open", ("Assets:Bank", Money(1000)), ("Equity:Open", None)))
        l.add(txn(date(2024, 1, 10), "Later2", ("Assets:Bank", Money(-100)), ("Expenses:X", None)))
        reg = l.register("Assets:Bank")
        self.assertEqual([r[1] for r in reg], ["Open", "Later", "Later2"])
        self.assertEqual([r[3].cents for r in reg], [1000, 700, 600])
''',
    },
    "U14": {
        "issue": "trial_balance() lists accounts whose balance is zero; for example a credit card that has been paid off shows up with 0.00 USD. It should contain only accounts with a non-zero balance.",
        "ops": [("ledgerlite/ledger.py", "                if not b.is_zero():\n                    out[name] = b\n        return out", "                out[name] = b\n        return out")],
        "verify": '''class U14(unittest.TestCase):
    def test_zero_excluded(self):
        l = sample()
        tb = l.trial_balance(as_of=date(2024, 2, 10))
        self.assertNotIn("Liabilities:CreditCard", tb)
        self.assertTrue(all(not m.is_zero() for m in tb.values()))
        self.assertEqual(sum(m.cents for m in tb.values()), 0)
''',
    },
    "U15": {
        "issue": "Tags containing a hyphen are cut short when parsing a journal: '#day-trip' becomes the tag 'day', and '-trip' is left in the description. Tags may contain letters, digits, underscores and hyphens.",
        "ops": [("ledgerlite/journal.py", '_TAG = re.compile(r"#([A-Za-z0-9_-]+)")', '_TAG = re.compile(r"#(\\w+)")')],
        "verify": '''class U15(unittest.TestCase):
    def test_hyphen_tag(self):
        l = journal.parse("2024-03-09 Day trip fuel #day-trip #car_2\\n    Expenses:Fuel  48.75 USD\\n    Assets:Bank\\n")
        self.assertEqual(l.transactions[0].tags, {"day-trip", "car_2"})
        self.assertEqual(l.transactions[0].description, "Day trip fuel")
''',
    },
    "U16": {
        "issue": "journal.parse fails on files with comments: parsing data/sample.journal raises JournalError at line 1. Comments start with ';' and may be on a line of their own or at the end of any line, including after an amount.",
        "ops": [("ledgerlite/journal.py", "        line = _strip_comment(raw)\n", "        line = raw.rstrip()\n")],
        "verify": '''class U16(unittest.TestCase):
    def test_comments(self):
        text = "; header comment\\n2024-01-05 Coffee ; note\\n    Expenses:Coffee  4.50 USD ; flat white\\n    Assets:Bank\\n"
        l = journal.parse(text)
        self.assertEqual(l.transactions[0].description, "Coffee")
        self.assertEqual(l.balance("Expenses:Coffee"), Money(450))

    def test_sample(self):
        self.assertEqual(len(sample().transactions), 13)
''',
    },
    "U17": {
        "issue": "JournalError messages report the wrong line number: a bad amount on line 3 of a journal is reported as 'line 2'. Line numbers must be 1-based and point at the offending line (for an unbalanced transaction, at its header line).",
        "ops": [("ledgerlite/journal.py", "for line_no, raw in enumerate(text.splitlines(), start=1):", "for line_no, raw in enumerate(text.splitlines()):")],
        "verify": '''class U17(unittest.TestCase):
    def test_bad_amount_line(self):
        with self.assertRaises(journal.JournalError) as cm:
            journal.parse("2024-01-05 X\\n    Expenses:A  1.00 USD\\n    Assets:B  abc\\n")
        self.assertEqual(cm.exception.line_no, 3)

    def test_unbalanced_header_line(self):
        with self.assertRaises(journal.JournalError) as cm:
            journal.parse("; c\\n2024-01-05 X\\n    Expenses:A  1.00 USD\\n    Assets:B  -2.00 USD\\n")
        self.assertEqual(cm.exception.line_no, 2)
''',
    },
    "U18": {
        "issue": "Journals exported from our spreadsheet put a single tab between the account and the amount. Those postings aren't parsed: the amount ends up as part of the account name and the transaction fails to balance. A tab, or two or more spaces, should separate the account from the amount.",
        "ops": [("ledgerlite/journal.py", '_SPLIT = re.compile(r"\\t+|\\s{2,}")', '_SPLIT = re.compile(r"\\s{2,}")')],
        "verify": '''class U18(unittest.TestCase):
    def test_tab(self):
        l = journal.parse("2024-01-05 Coffee\\n\\tExpenses:Food Out\\t4.50 USD\\n\\tAssets:Bank\\n")
        self.assertEqual(l.balance("Expenses:Food Out"), Money(450))
        self.assertIn("Expenses:Food Out", l.chart)
''',
    },
    "U19": {
        "issue": "Importing the same bank CSV twice adds every transaction a second time instead of skipping duplicates. A duplicate is a row with the same date, amount and description, where the description comparison ignores case and extra whitespace.",
        "ops": [("ledgerlite/csv_import.py", "        key = (when, _normalise(description), amount)", "        key = (when, description, amount)")],
        "verify": '''class U19(unittest.TestCase):
    CSV = "date,description,amount\\n2024-04-02,PAYROLL ACME,3200.00\\n2024-04-04,Corner Coffee,-4.80\\n"

    def test_reimport(self):
        l = Ledger()
        r1 = import_csv(self.CSV, l, "Assets:Bank")
        r2 = import_csv(self.CSV, l, "Assets:Bank")
        self.assertEqual((r1.added, r2.added, r2.skipped_duplicates), (2, 0, 2))

    def test_case_whitespace(self):
        l = Ledger()
        import_csv(self.CSV, l, "Assets:Bank")
        r = import_csv("date,description,amount\\n2024-04-04,corner   coffee,-4.80\\n", l, "Assets:Bank")
        self.assertEqual(r.skipped_duplicates, 1)
''',
    },
    "U20": {
        "issue": "When several categorisation rules match a CSV row, the last matching rule is used. The first matching rule should win (as the categorise docstring says). Example: with rules [('coffee', 'Expenses:Food:Coffee'), ('corner', 'Expenses:Misc')], 'Corner Coffee' should go to Expenses:Food:Coffee.",
        "ops": [("ledgerlite/csv_import.py", "    for rule in rules:\n        if rule.matches(description):\n            return rule.account\n    return default_account", "    match = default_account\n    for rule in rules:\n        if rule.matches(description):\n            match = rule.account\n    return match")],
        "verify": '''class U20(unittest.TestCase):
    def test_first_wins(self):
        rules = [Rule("coffee", "Expenses:Food:Coffee"), Rule("corner", "Expenses:Misc")]
        self.assertEqual(categorise("Corner Coffee", rules, "Expenses:Other"), "Expenses:Food:Coffee")
        self.assertEqual(categorise("Corner Shop", rules, "Expenses:Other"), "Expenses:Misc")
        self.assertEqual(categorise("Train", rules, "Expenses:Other"), "Expenses:Other")
''',
    },
    "U21": {
        "issue": "A single bad row in a bank CSV (for example an unparseable date) makes import_csv raise, and nothing after it is imported. Bad rows should be recorded in ImportResult.errors as (CSV line number, message), counting the header as line 1, and the import should continue with the remaining rows.",
        "ops": [("ledgerlite/csv_import.py", '        try:\n            when = parse_date(row["date"])\n            amount = _row_amount(row, currency)\n        except ValueError as e:\n            result.errors.append((line, str(e)))\n            continue\n', '        when = parse_date(row["date"])\n        amount = _row_amount(row, currency)\n')],
        "verify": '''class U21(unittest.TestCase):
    def test_bad_row_continues(self):
        csv_text = "date,description,amount\\n2024-04-02,Pay,3200.00\\nnot-a-date,Oops,-1.00\\n2024-04-04,Coffee,-4.80\\n"
        l = Ledger()
        r = import_csv(csv_text, l, "Assets:Bank")
        self.assertEqual(r.added, 2)
        self.assertEqual([e[0] for e in r.errors], [3])
''',
    },
    "U22": {
        "issue": "The income statement shows income as a negative number (Income:Salary is -9,600.00 USD for Q1 in data/sample.journal), and the net figure is wrong as a result. Income and expenses should both be shown as positive amounts, with net = income - expenses.",
        "ops": [("ledgerlite/reports.py", "                out[name] = Money(raw * ledger.chart.get(name).normal_sign, currency)", "                out[name] = Money(raw, currency)")],
        "verify": '''class U22(unittest.TestCase):
    def test_signs(self):
        r = reports.income_statement(sample(), date(2024, 1, 1), date(2024, 3, 31))
        self.assertEqual(r["income"]["Income:Salary"], Money(960000))
        self.assertEqual(r["total_expenses"], Money(440145))
        self.assertEqual(r["net"], Money(519855))
''',
    },
    "U23": {
        "issue": "monthly_summary ignores the start and end dates within the first and last month: a summary from 2024-01-10 to 2024-02-15 includes spending from 1-9 January and 16-29 February. Partial months should count only the days inside the requested range.",
        "ops": [("ledgerlite/reports.py", "        m_start = max(start, date(year, month, 1))\n        m_end = min(end, month_end(date(year, month, 1)))", "        m_start = date(year, month, 1)\n        m_end = month_end(date(year, month, 1))")],
        "verify": '''class U23(unittest.TestCase):
    def test_partial_months(self):
        rows = reports.monthly_summary(sample(), date(2024, 1, 10), date(2024, 2, 15))
        self.assertEqual(rows, [("2024-01", Money(148620)), ("2024-02", Money(6200))])
''',
    },
    "U24": {
        "issue": "Budget variance marks an account as over budget when spending exactly equals the budget. 'over' should only be true when actual spending is greater than the budget.",
        "ops": [("ledgerlite/budget.py", "actual.cents > budget.cents))", "actual.cents >= budget.cents))")],
        "verify": '''class U24(unittest.TestCase):
    def test_exact_not_over(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 3), "Food", ("Expenses:Food", Money(5000)), ("Assets:Bank", None)))
        b = Budget()
        b.set("Expenses:Food", 2024, 1, Money(5000))
        row = b.variance(l, 2024, 1)[0]
        self.assertFalse(row.over)
        self.assertEqual(row.remaining, Money(0))
        b.set("Expenses:Food", 2024, 1, Money(4999))
        self.assertTrue(b.variance(l, 2024, 1)[0].over)
''',
    },
    "U25": {
        "issue": "reports.format_table misaligns columns when a cell is wider than its header: rows run into each other and amounts don't line up. Each column should be as wide as its widest cell (header included), with numbers right-aligned.",
        "ops": [("ledgerlite/reports.py", "    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]", "    widths = [len(h) for h in cells[0]]")],
        "verify": '''class U25(unittest.TestCase):
    def test_widths(self):
        out = reports.format_table(["Item", "Amt"], [["Groceries and more", Money(123456)], ["Tea", Money(5)]])
        lines = out.splitlines()
        self.assertEqual(lines[2].index("Groceries and more"), 0)
        ends = {len(l) for l in (lines[2], lines[3])}
        self.assertEqual(len(ends), 1)
        self.assertTrue(lines[3].endswith("0.05 USD"))
        self.assertGreaterEqual(len(lines[1].split()[0]), len("Groceries and more"))
''',
    },
    "U26": {
        "issue": "journal.dump(ledger) is not implemented (it raises NotImplementedError), so the CLI 'import' command crashes. Implement dump so that journal.parse() reads its output back to the same transactions: same dates, descriptions, tags, accounts and amounts, with every amount written explicitly including its currency. Then check that 'python3 -m ledgerlite.cli import <csv> <journal> --bank <account>' works end to end: it loads the journal, imports the CSV and writes the updated journal back.",
        "ops": [("ledgerlite/journal.py", '''    blocks = []
    for txn in ledger.transactions:
        tags = "".join(f" #{t}" for t in sorted(txn.tags))
        lines = [f"{txn.date.isoformat()} {txn.description}{tags}"]
        width = max(len(p.account) for p in txn.postings)
        for p in txn.postings:
            lines.append(f"    {p.account.ljust(width)}  {p.amount.format()}")
        blocks.append("\\n".join(lines))
    return "\\n\\n".join(blocks) + ("\\n" if blocks else "")''', "    raise NotImplementedError")],
        "verify": '''class U26(unittest.TestCase):
    @staticmethod
    def key(l):
        return [(t.date, t.description, t.tags, [(p.account, p.amount) for p in t.postings]) for t in l.transactions]

    def test_roundtrip_sample(self):
        l = sample()
        self.assertEqual(self.key(journal.parse(journal.dump(l))), self.key(l))

    def test_roundtrip_currencies(self):
        l = Ledger()
        l.add(txn(date(2024, 5, 1), "Trip 1 to Lyon", ("Assets:EUR", Money(-123456, "EUR")), ("Expenses:Travel:Hotels", None), tags=("travel", "day-trip")))
        self.assertEqual(self.key(journal.parse(journal.dump(l))), self.key(l))

    def test_cli_import(self):
        from ledgerlite import cli
        with tempfile.TemporaryDirectory() as d:
            jp, cp = os.path.join(d, "j.journal"), os.path.join(d, "b.csv")
            with open(SAMPLE) as src, open(jp, "w") as dst:
                dst.write(src.read())
            with open(cp, "w") as f:
                f.write("date,description,amount\\n2024-04-02,Payroll,3200.00\\n2024-04-04,Coffee,-4.80\\n")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main(["import", cp, jp, "--bank", "Assets:Bank:Checking"])
            self.assertEqual(rc, 0)
            with open(jp) as f:
                l = journal.parse(f.read())
            self.assertEqual(len(l.transactions), 15)
            self.assertEqual(l.balance("Assets:Bank:Checking"), Money(780930 + 320000 - 480))
''',
    },
    "U27": {
        "issue": "reports.monthly_summary raises NotImplementedError, so 'python3 -m ledgerlite.cli report monthly ...' crashes. Implement it as its docstring describes: one ('YYYY-MM', total) row for every month from start to end inclusive; totals in the root account's normal sign (expenses positive); months with no activity included with a zero total; partial first and last months counting only days within the range.",
        "ops": [("ledgerlite/reports.py", '''    rows = []
    sign = ledger.chart.get(root).normal_sign if root in ledger.chart else 1
    for year, month in months_between(start, end):
        m_start = max(start, date(year, month, 1))
        m_end = min(end, month_end(date(year, month, 1)))
        raw = ledger.change(root, m_start, m_end, currency) if root in ledger.chart else Money.zero(currency)
        rows.append((f"{year:04d}-{month:02d}", raw * sign))
    return rows''', "    raise NotImplementedError")],
        "verify": '''class U27(unittest.TestCase):
    def test_full_months(self):
        rows = reports.monthly_summary(sample(), date(2024, 1, 1), date(2024, 4, 30))
        self.assertEqual(rows, [("2024-01", Money(149070)), ("2024-02", Money(146200)),
                                ("2024-03", Money(144875)), ("2024-04", Money(0))])

    def test_income_root(self):
        rows = reports.monthly_summary(sample(), date(2024, 1, 1), date(2024, 1, 31), root="Income")
        self.assertEqual(rows, [("2024-01", Money(320000))])

    def test_partial(self):
        rows = reports.monthly_summary(sample(), date(2024, 1, 10), date(2024, 2, 15))
        self.assertEqual(rows, [("2024-01", Money(148620)), ("2024-02", Money(6200))])
''',
    },
    "U28": {
        "issue": "reports.balance_sheet(ledger, as_of) raises NotImplementedError. Implement it to return a dict with keys assets, liabilities, equity (each a dict of account name -> Money), total_assets, total_liabilities, total_equity and balanced. Show amounts in each account's normal sign (so normal balances are positive), list only non-zero leaf accounts, and put retained earnings (all net income up to as_of) under 'Equity:Retained Earnings', so that assets == liabilities + equity and 'balanced' is True.",
        "ops": [("ledgerlite/reports.py", '''    def section(root):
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
            "balanced": total(assets) == total(liabilities) + total(equity)}''', "    raise NotImplementedError")],
        "verify": '''class U28(unittest.TestCase):
    def test_sample_q1(self):
        bs = reports.balance_sheet(sample(), date(2024, 3, 31))
        self.assertTrue(bs["balanced"])
        self.assertEqual(bs["total_assets"], Money(780930))
        self.assertEqual(bs["liabilities"], {"Liabilities:CreditCard": Money(11075)})
        self.assertEqual(bs["equity"]["Equity:Retained Earnings"], Money(519855))
        self.assertEqual(bs["equity"]["Equity:Opening Balances"], Money(250000))

    def test_as_of(self):
        bs = reports.balance_sheet(sample(), date(2024, 1, 4))
        self.assertEqual(bs["total_assets"], Money(570000))
        self.assertTrue(bs["balanced"])
''',
    },
    "U29": {
        "issue": "Some banks export separate 'debit' and 'credit' columns instead of a single signed 'amount' column. Extend import_csv to accept either format: debit = money leaving the bank account (negative), credit = money arriving (positive). A row with both or neither set is an error recorded in ImportResult.errors. A CSV must have date and description columns plus either amount, or both debit and credit.",
        "ops": [("ledgerlite/csv_import.py", '''    if row.get("amount", "").strip():
        return Money.parse(row["amount"], currency)
    debit, credit = (row.get("debit") or "").strip(), (row.get("credit") or "").strip()
    if debit and credit:
        raise ValueError("both debit and credit are set")
    if debit:
        return -abs(Money.parse(debit, currency))
    if credit:
        return abs(Money.parse(credit, currency))
    raise ValueError("no amount")''', '''    return Money.parse(row["amount"], currency)'''),
                ("ledgerlite/csv_import.py", '''    if not {"date", "description"} <= fields or not ("amount" in fields or {"debit", "credit"} <= fields):
        raise ValueError("CSV needs date, description and amount (or debit and credit) columns")''', '''    if not {"date", "description", "amount"} <= fields:
        raise ValueError("CSV needs date, description and amount columns")''')],
        "verify": '''class U29(unittest.TestCase):
    def test_debit_credit(self):
        csv_text = "date,description,debit,credit\\n2024-04-02,Pay,,3200.00\\n2024-04-04,Coffee,4.80,\\n2024-04-05,Both,1.00,1.00\\n2024-04-06,Neither,,\\n"
        l = Ledger()
        r = import_csv(csv_text, l, "Assets:Bank")
        self.assertEqual(r.added, 2)
        self.assertEqual(l.balance("Assets:Bank"), Money(320000 - 480))
        self.assertEqual([e[0] for e in r.errors], [4, 5])

    def test_missing_columns(self):
        with self.assertRaises(ValueError):
            import_csv("date,description,debit\\n2024-04-02,Pay,1.00\\n", Ledger(), "Assets:Bank")
''',
    },
    "U30": {
        "issue": "Add tag filtering. Ledger.postings(..., tag='food') should yield only postings from transactions that carry that tag, and the CLI balance command should accept --tag TAG to show balances computed only from tagged transactions, e.g. 'python3 -m ledgerlite.cli balance data/sample.journal Expenses --tag social'.",
        "ops": [("ledgerlite/ledger.py", "                 tag: str | None = None, include_children: bool = True) -> Iterator", "                 include_children: bool = True) -> Iterator"),
                ("ledgerlite/ledger.py", "            if tag is not None and tag not in txn.tags:\n                continue\n", ""),
                ("ledgerlite/cli.py", '''        elif args.tag:
            b = Money(sum(p.amount.cents for _, p in ledger.postings(name, end=as_of, tag=args.tag)
                          if p.amount.currency == "USD"))
''', ""),
                ("ledgerlite/cli.py", '    b.add_argument("--tag")\n', "")],
        "verify": '''class U30(unittest.TestCase):
    def test_postings_tag(self):
        l = sample()
        descs = {t.description for t, _ in l.postings("Expenses", tag="food")}
        self.assertEqual(descs, {"Coffee with Sam", "Groceries", "Dinner out"})

    def test_cli_tag(self):
        from ledgerlite import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["balance", SAMPLE, "Expenses", "--tag", "social"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("66.50 USD", out)
        self.assertNotIn("Rent", out)
''',
    },
}

ISSUES.update({
    "U31": {
        "issue": "Add budget files and a 'budget' command. (1) Add parse_budget(text, currency='USD') to ledgerlite/budget.py, returning a Budget. Each non-blank line that isn't a ';' comment is 'YYYY-MM  Account:Name  amount', with fields separated by two or more spaces or a tab; see data/budget.txt. A malformed line, a currency other than the budget's, or a repeated (month, account) raises ValueError('line N: ...') with the 1-based line number. (2) Add a CLI command: 'python3 -m ledgerlite.cli budget JOURNAL BUDGET_FILE --month YYYY-MM' prints a table with columns Account, Budget, Actual, Remaining and Status, where Status is OVER when the account is over budget and ok otherwise.",
        "ops": [("ledgerlite/budget.py", "from .dates import month_end, parse_date", "from .dates import month_end"),
                ("ledgerlite/budget.py", _cut("ledgerlite/budget.py", "\n\ndef parse_budget("), "\n"),
                ("ledgerlite/cli.py", "from .budget import parse_budget\n", ""),
                ("ledgerlite/cli.py", _cut("ledgerlite/cli.py", "def cmd_budget(args)", "def cmd_register(args)"), ""),
                ("ledgerlite/cli.py", _cut("ledgerlite/cli.py", '    bu = sub.add_parser("budget")', '    rg = sub.add_parser("register")'), "")],
        "verify": """class U31(unittest.TestCase):
    def test_parse(self):
        from ledgerlite.budget import parse_budget
        b = parse_budget("; c\\n2024-01  Expenses:Food   150.00 USD\\n2024-01\\tExpenses:Rent\\t1,400.00\\n")
        self.assertEqual(b.get("Expenses:Food", 2024, 1), Money(15000))
        self.assertEqual(b.get("Expenses:Rent", 2024, 1), Money(140000))
        self.assertEqual(b.accounts(2024, 1), ["Expenses:Food", "Expenses:Rent"])

    def test_errors(self):
        from ledgerlite.budget import parse_budget
        for text, line in [("2024-01  Expenses:Food  1.00\\n2024-01  Expenses:Food  2.00\\n", 2),
                           ("\\n2024-13  Expenses:Food  1.00\\n", 2),
                           ("2024-01  Expenses:Food  1.00 EUR\\n", 1),
                           ("2024-01 Expenses:Food 1.00\\n", 1)]:
            with self.assertRaises(ValueError) as cm:
                parse_budget(text)
            self.assertIn(f"line {line}", str(cm.exception))

    def test_cli(self):
        from ledgerlite import cli
        bp = os.path.join(os.path.dirname(SAMPLE), "budget.txt")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["budget", SAMPLE, bp, "--month", "2024-02"])
        self.assertEqual(rc, 0)
        food = next(l for l in buf.getvalue().splitlines() if l.startswith("Expenses:Food"))
        self.assertIn("62.00 USD", food)
        self.assertIn("OVER", food)
        rent = next(l for l in buf.getvalue().splitlines() if l.startswith("Expenses:Housing"))
        self.assertTrue(rent.rstrip().endswith("ok"))
""",
    },
    "U32": {
        "issue": "Add a 'register' command. 'python3 -m ledgerlite.cli register JOURNAL ACCOUNT' prints the account's register (columns Date, Description, Amount, Balance) as a table. With --csv it prints CSV instead, produced by a new function reports.register_csv(rows) that takes Ledger.register() rows. The CSV has the header date,description,amount,currency,balance; amounts are plain decimals with a '.' and no thousands separators (e.g. -1400.00); descriptions that contain commas must be quoted.",
        "ops": [("ledgerlite/reports.py", _cut("ledgerlite/reports.py", "\n\ndef register_csv("), "\n"),
                ("ledgerlite/cli.py", _cut("ledgerlite/cli.py", "def cmd_register(args)", "def cmd_report(args)"), ""),
                ("ledgerlite/cli.py", _cut("ledgerlite/cli.py", '    rg = sub.add_parser("register")', '    i = sub.add_parser("import")'), "")],
        "verify": """class U32(unittest.TestCase):
    def test_register_csv(self):
        l = Ledger()
        l.add(txn(date(2024, 1, 1), "Rent, January", ("Expenses:Rent", Money(140000)), ("Assets:Bank", None)))
        out = reports.register_csv(l.register("Assets:Bank"))
        self.assertEqual(out.splitlines(), ["date,description,amount,currency,balance",
                                            '2024-01-01,"Rent, January",-1400.00,USD,-1400.00'])

    def test_cli_csv(self):
        from ledgerlite import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["register", SAMPLE, "Liabilities:CreditCard", "--csv"])
        self.assertEqual(rc, 0)
        lines = buf.getvalue().splitlines()
        self.assertEqual(lines[0], "date,description,amount,currency,balance")
        self.assertEqual(lines[-1], "2024-03-09,Day trip fuel,-48.75,USD,-110.75")
        self.assertEqual(len(lines), 5)

    def test_cli_table(self):
        from ledgerlite import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.main(["register", SAMPLE, "Liabilities:CreditCard"])
        self.assertIn("Day trip fuel", buf.getvalue())
        self.assertIn("-110.75 USD", buf.getvalue())
""",
    },
    "U33": {
        "issue": "data/sample.journal now contains a price directive ('P 2024-03-01 EUR 1.10 USD') and a EUR cash account, and journal.parse rejects the file. Add exchange-rate support: (1) a PriceDB class in ledgerlite/prices.py with add(when, base, quote, rate), rate(base, quote, as_of=None) and convert(money, quote, as_of=None). A lookup uses the latest rate on or before as_of, falls back to the inverse of the reverse pair, and raises NoPrice (a LookupError) when no rate is known; converted amounts round half up to the cent. (2) journal.parse accepts 'P date base rate quote' lines, meaning 1 base = rate quote from that date, and stores them in ledger.prices; a malformed price line raises JournalError with its line number. (3) Ledger.balance_converted(account, target, as_of=None) converts each currency's total to target at the rate as of that date and sums them. (4) Add a --convert CURRENCY option to the CLI balance command.",
        "ops": [("ledgerlite/prices.py", _cut("ledgerlite/prices.py", '"""Exchange rates'), '"""Exchange rates between currencies (not implemented yet)."""\n'),
                ("ledgerlite/ledger.py", "from .prices import PriceDB\n", ""),
                ("ledgerlite/ledger.py", "        self.prices = PriceDB()\n", ""),
                ("ledgerlite/ledger.py", _cut("ledgerlite/ledger.py", "    def balance_converted(", "    def trial_balance("), ""),
                ("ledgerlite/journal.py", "from decimal import Decimal\n", ""),
                ("ledgerlite/journal.py", _cut("ledgerlite/journal.py", "    P 2024-01-01 EUR 1.10 USD\n", "A header line is"), ""),
                ("ledgerlite/journal.py", _cut("ledgerlite/journal.py", '        if not raw[0].isspace() and line.startswith("P "):', '        if not raw[0].isspace():\n            finish()\n            head'), ""),
                ("ledgerlite/cli.py", "        if args.convert:\n            b = ledger.balance_converted(name, args.convert, as_of)\n        elif args.tag:", "        if args.tag:"),
                ("ledgerlite/cli.py", '    b.add_argument("--convert", metavar="CURRENCY")\n', "")],
        "verify": """class U33(unittest.TestCase):
    def test_pricedb(self):
        from ledgerlite.prices import NoPrice, PriceDB
        db = PriceDB()
        db.add(date(2024, 1, 1), "EUR", "USD", "1.10")
        db.add(date(2024, 2, 1), "EUR", "USD", "1.20")
        self.assertEqual(str(db.rate("EUR", "USD", date(2024, 1, 15))), "1.10")
        self.assertEqual(str(db.rate("EUR", "USD")), "1.20")
        self.assertEqual(db.convert(Money(1000, "USD"), "EUR", date(2024, 2, 5)), Money(833, "EUR"))
        self.assertEqual(db.convert(Money(1005, "EUR"), "USD", date(2024, 1, 2)), Money(1106, "USD"))
        with self.assertRaises(NoPrice):
            db.rate("EUR", "USD", date(2023, 12, 31))
        with self.assertRaises(LookupError):
            db.rate("GBP", "USD")

    def test_journal_prices(self):
        l = sample()
        self.assertEqual(l.balance_converted("Assets", "USD"), Money(802930))
        self.assertEqual(l.balance_converted("Assets:Cash", "USD"), Money(22000))
        with self.assertRaises(journal.JournalError) as cm:
            journal.parse("; x\\nP 2024-01-01 EUR USD\\n")
        self.assertEqual(cm.exception.line_no, 2)

    def test_cli_convert(self):
        from ledgerlite import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["balance", SAMPLE, "Assets", "--convert", "USD"])
        self.assertEqual(rc, 0)
        self.assertIn("8,029.30 USD", buf.getvalue())
""",
    },
})

# task_id -> issues. 01-15 single issue; 16-30 combined (target: long trajectories).
TASK_ISSUES: dict[str, list[str]] = {
    # 3-5 issues per task; features (U26-U33) paired with bugs. Avoided pairs, whose edits overlap:
    # U23+U27 (both edit monthly_summary) and U30+U33 (both edit the CLI balance branch).
    "w1-01": ["U01", "U02", "U03", "U04"],
    "w1-02": ["U05", "U06", "U07"],
    "w1-03": ["U08", "U09", "U14"],
    "w1-04": ["U10", "U11", "U12", "U13"],
    "w1-05": ["U15", "U16", "U17", "U18"],
    "w1-06": ["U19", "U20", "U21"],
    "w1-07": ["U22", "U23", "U24", "U25"],
    "w1-08": ["U26", "U13", "U03"],
    "w1-09": ["U27", "U05", "U22"],
    "w1-10": ["U28", "U22", "U12"],
    "w1-11": ["U29", "U21", "U06"],
    "w1-12": ["U30", "U09", "U15"],
    "w1-13": ["U31", "U07", "U24"],
    "w1-14": ["U32", "U25", "U13"],
    "w1-15": ["U33", "U18", "U02"],
    "w1-16": ["U26", "U19", "U20", "U16"],
    "w1-17": ["U27", "U28", "U07"],
    "w1-18": ["U31", "U32", "U03"],
    "w1-19": ["U33", "U17", "U11", "U04"],
    "w1-20": ["U29", "U30", "U10"],
    "w1-21": ["U01", "U06", "U14", "U23", "U25"],
    "w1-22": ["U02", "U08", "U12", "U19", "U24"],
    "w1-23": ["U26", "U33", "U01"],
    "w1-24": ["U31", "U28", "U05"],
    "w1-25": ["U32", "U30", "U17", "U21"],
    "w1-26": ["U27", "U29", "U15"],
    "w1-27": ["U33", "U31", "U09"],
    "w1-28": ["U26", "U32", "U11", "U20"],
    "w1-29": ["U28", "U30", "U04", "U18"],
    "w1-30": ["U31", "U27", "U13", "U16", "U10"],
}


def build_task(task_id: str) -> dict:
    issues = TASK_ISSUES[task_id]
    prompt = "Please resolve these issues in the ledgerlite repository:\n\n" + "\n\n".join(
            f"{i}. {ISSUES[u]['issue']}" for i, u in enumerate(issues, 1))
    ops = [op for u in issues for op in ISSUES[u]["ops"]]
    verify = VERIFY_HEADER + "\n\n" + "\n\n".join(ISSUES[u]["verify"] for u in issues) + \
        '\n\nif __name__ == "__main__":\n    unittest.main()\n'
    return {"task_id": task_id, "issues": issues, "prompt": prompt, "ops": ops, "verify": verify}


def all_tasks() -> list[dict]:
    return [build_task(t) for t in TASK_ISSUES]
