"""Command line: python3 -m ledgerlite.cli <command> ..."""
from __future__ import annotations

import argparse
import sys

from . import journal, reports
from .budget import parse_budget
from .csv_import import import_csv
from .dates import parse_date
from .money import Money


def _load(path):
    with open(path) as f:
        return journal.parse(f.read())


def cmd_balance(args) -> int:
    ledger = _load(args.journal)
    as_of = parse_date(args.as_of) if args.as_of else None
    names = ledger.chart.descendants(args.account) if args.account else ledger.chart.names()
    rows = []
    for name in names:
        if args.convert:
            b = ledger.balance_converted(name, args.convert, as_of)
        elif args.tag:
            b = Money(sum(p.amount.cents for _, p in ledger.postings(name, end=as_of, tag=args.tag)
                          if p.amount.currency == "USD"))
        else:
            b = ledger.balance(name, as_of)
        if not b.is_zero():
            rows.append(["  " * name.count(":") + name.rsplit(":", 1)[-1], b])
    print(reports.format_table(["Account", "Balance"], rows))
    return 0


def cmd_budget(args) -> int:
    ledger = _load(args.journal)
    with open(args.budget) as f:
        budget = parse_budget(f.read())
    first = parse_date(args.month + "-01")
    rows = [[r.account, r.budget, r.actual, r.remaining, "OVER" if r.over else "ok"]
            for r in budget.variance(ledger, first.year, first.month)]
    print(reports.format_table(["Account", "Budget", "Actual", "Remaining", "Status"], rows))
    return 0


def cmd_register(args) -> int:
    ledger = _load(args.journal)
    rows = ledger.register(args.account)
    if args.csv:
        sys.stdout.write(reports.register_csv(rows))
    else:
        print(reports.format_table(["Date", "Description", "Amount", "Balance"],
                                   [[d.isoformat(), desc, amt, bal] for d, desc, amt, bal in rows]))
    return 0


def cmd_report(args) -> int:
    ledger = _load(args.journal)
    start, end = parse_date(args.start), parse_date(args.end)
    if args.kind == "income":
        r = reports.income_statement(ledger, start, end)
        rows = [[n, m] for n, m in r["income"].items()] + [["Total income", r["total_income"]]]
        rows += [[n, m] for n, m in r["expenses"].items()] + [["Total expenses", r["total_expenses"]], ["Net", r["net"]]]
    else:
        rows = [[month, total] for month, total in reports.monthly_summary(ledger, start, end)]
    print(reports.format_table(["Item", "Amount"], rows))
    return 0


def cmd_import(args) -> int:
    ledger = _load(args.journal)
    with open(args.csv) as f:
        result = import_csv(f.read(), ledger, args.bank)
    with open(args.journal, "w") as f:
        f.write(journal.dump(ledger))
    print(f"added {result.added}, skipped {result.skipped_duplicates} duplicates, {len(result.errors)} errors")
    for line, msg in result.errors:
        print(f"  line {line}: {msg}", file=sys.stderr)
    return 1 if result.errors else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ledgerlite")
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("balance")
    b.add_argument("journal")
    b.add_argument("account", nargs="?")
    b.add_argument("--as-of")
    b.add_argument("--tag")
    b.add_argument("--convert", metavar="CURRENCY")
    b.set_defaults(func=cmd_balance)
    r = sub.add_parser("report")
    r.add_argument("kind", choices=["income", "monthly"])
    r.add_argument("journal")
    r.add_argument("--from", dest="start", required=True)
    r.add_argument("--to", dest="end", required=True)
    r.set_defaults(func=cmd_report)
    bu = sub.add_parser("budget")
    bu.add_argument("journal")
    bu.add_argument("budget")
    bu.add_argument("--month", required=True, help="YYYY-MM")
    bu.set_defaults(func=cmd_budget)
    rg = sub.add_parser("register")
    rg.add_argument("journal")
    rg.add_argument("account")
    rg.add_argument("--csv", action="store_true")
    rg.set_defaults(func=cmd_register)
    i = sub.add_parser("import")
    i.add_argument("csv")
    i.add_argument("journal")
    i.add_argument("--bank", required=True)
    i.set_defaults(func=cmd_import)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
