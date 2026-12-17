import unittest
from datetime import date
from pathlib import Path

from ledgerlite import journal, reports
from ledgerlite.money import Money

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample.journal"


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.l = journal.parse(SAMPLE.read_text())

    def test_income_statement_q1(self):
        r = reports.income_statement(self.l, date(2024, 1, 1), date(2024, 3, 31))
        self.assertEqual(r["total_income"], Money(960000))

    def test_format_table_has_header_rule(self):
        out = reports.format_table(["A", "B"], [["x", Money(100)]])
        self.assertEqual(out.splitlines()[1].strip()[0], "-")


if __name__ == "__main__":
    unittest.main()
