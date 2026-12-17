import unittest
from datetime import date

from ledgerlite import Ledger, Money, Posting, Transaction, UnbalancedTransaction


def txn(d, desc, *postings, tags=()):
    return Transaction(d, desc, [Posting(a, m) for a, m in postings], set(tags))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.l = Ledger()
        self.l.add(txn(date(2024, 1, 1), "Open", ("Assets:Bank:Checking", Money(100000)), ("Equity:Opening", None)))
        self.l.add(txn(date(2024, 1, 5), "Coffee", ("Expenses:Food:Coffee", Money(450)), ("Assets:Bank:Checking", None)))

    def test_auto_balance(self):
        self.assertEqual(self.l.balance("Assets:Bank:Checking"), Money(99550))

    def test_rollup(self):
        self.assertEqual(self.l.balance("Expenses"), Money(450))

    def test_unbalanced(self):
        with self.assertRaises(UnbalancedTransaction):
            self.l.add(txn(date(2024, 1, 6), "Bad", ("Expenses:Food", Money(100)), ("Assets:Bank:Checking", Money(-90))))

    def test_trial_balance_sums_to_zero(self):
        tb = self.l.trial_balance()
        self.assertEqual(sum(m.cents for m in tb.values()), 0)


if __name__ == "__main__":
    unittest.main()
