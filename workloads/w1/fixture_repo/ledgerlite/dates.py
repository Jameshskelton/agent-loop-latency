"""Date helpers."""
from __future__ import annotations

import calendar
import re
from datetime import date

_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_DMY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def parse_date(text: str) -> date:
    """Parse YYYY-MM-DD or DD/MM/YYYY."""
    text = text.strip()
    m = _ISO.fullmatch(text)
    if m:
        y, mo, d = (int(g) for g in m.groups())
        return date(y, mo, d)
    m = _DMY.fullmatch(text)
    if m:
        d, mo, y = (int(g) for g in m.groups())
        return date(y, mo, d)
    raise ValueError(f"unrecognised date {text!r}")


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    """Add n months, clamping the day to the end of the target month."""
    index = d.year * 12 + (d.month - 1) + n
    year, month = divmod(index, 12)
    month += 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def months_between(start: date, end: date) -> list[tuple[int, int]]:
    """(year, month) pairs from start's month to end's month, inclusive."""
    out = []
    cur = month_start(start)
    while cur <= end:
        out.append((cur.year, cur.month))
        cur = add_months(cur, 1)
    return out
