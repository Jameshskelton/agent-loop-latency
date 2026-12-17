import unittest
from datetime import date

from ledgerlite.dates import add_months, months_between, parse_date


class DateTests(unittest.TestCase):
    def test_parse_iso(self):
        self.assertEqual(parse_date("2024-03-09"), date(2024, 3, 9))

    def test_add_months(self):
        self.assertEqual(add_months(date(2024, 1, 15), 1), date(2024, 2, 15))

    def test_months_between(self):
        self.assertEqual(months_between(date(2024, 1, 10), date(2024, 3, 1)),
                         [(2024, 1), (2024, 2), (2024, 3)])


if __name__ == "__main__":
    unittest.main()
