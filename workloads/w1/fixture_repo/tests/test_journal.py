import unittest
from datetime import date
from pathlib import Path

from ledgerlite import journal
from ledgerlite.money import Money

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample.journal"


class JournalTests(unittest.TestCase):
    def test_parse_sample(self):
        l = journal.parse(SAMPLE.read_text())
        self.assertEqual(len(l.transactions), 13)
        self.assertEqual(l.balance("Income:Salary"), Money(-960000))

    def test_tags(self):
        l = journal.parse("2024-01-05 Coffee #food\n    Expenses:Food  4.50 USD\n    Assets:Bank\n")
        self.assertEqual(l.transactions[0].tags, {"food"})
        self.assertEqual(l.transactions[0].date, date(2024, 1, 5))


if __name__ == "__main__":
    unittest.main()
