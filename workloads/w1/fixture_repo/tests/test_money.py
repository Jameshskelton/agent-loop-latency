import unittest

from ledgerlite.money import CurrencyMismatch, Money


class MoneyTests(unittest.TestCase):
    def test_parse_basic(self):
        self.assertEqual(Money.parse("12.34 USD"), Money(1234, "USD"))
        self.assertEqual(Money.parse("EUR 5"), Money(500, "EUR"))
        self.assertEqual(Money.parse("-1,234.50"), Money(-123450, "USD"))

    def test_add_and_mismatch(self):
        self.assertEqual(Money(100) + Money(250), Money(350))
        with self.assertRaises(CurrencyMismatch):
            Money(100, "USD") + Money(100, "EUR")

    def test_multiply(self):
        self.assertEqual(Money(1000) * 3, Money(3000))

    def test_format(self):
        self.assertEqual(Money(123456).format(), "1,234.56 USD")


if __name__ == "__main__":
    unittest.main()
