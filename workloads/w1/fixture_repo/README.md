# ledgerlite

A small double-entry bookkeeping library: money, accounts, transactions, a ledger,
a plain-text journal format, CSV import, budgets and reports.

Run the tests:

    python3 -m unittest discover -s tests

Command line:

    python3 -m ledgerlite.cli balance data/sample.journal Assets
    python3 -m ledgerlite.cli report income data/sample.journal --from 2024-01-01 --to 2024-03-31
