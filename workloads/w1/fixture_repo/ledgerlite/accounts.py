"""Accounts and the chart of accounts. Names are colon-separated paths, e.g. Assets:Bank:Checking."""
from __future__ import annotations

from dataclasses import dataclass

ROOTS = {"Assets": "asset", "Liabilities": "liability", "Equity": "equity",
         "Income": "income", "Expenses": "expense"}
# +1: balance is normally a debit (positive); -1: normally a credit (negative).
NORMAL_SIGN = {"asset": 1, "expense": 1, "liability": -1, "equity": -1, "income": -1}


class UnknownAccount(KeyError):
    pass


@dataclass(frozen=True)
class Account:
    name: str
    type: str

    @property
    def parent(self) -> str | None:
        return self.name.rsplit(":", 1)[0] if ":" in self.name else None

    @property
    def depth(self) -> int:
        return self.name.count(":")

    @property
    def leaf(self) -> str:
        return self.name.rsplit(":", 1)[-1]

    @property
    def normal_sign(self) -> int:
        return NORMAL_SIGN[self.type]


class Chart:
    def __init__(self) -> None:
        self._accounts: dict[str, Account] = {}

    def open(self, name: str) -> Account:
        """Open an account (and any missing parents). Re-opening returns the existing account."""
        parts = name.split(":")
        if any(not p.strip() for p in parts):
            raise ValueError(f"bad account name {name!r}")
        root = parts[0]
        if root not in ROOTS:
            raise ValueError(f"account must start with one of {sorted(ROOTS)}: {name!r}")
        for i in range(1, len(parts) + 1):
            path = ":".join(parts[:i])
            if path not in self._accounts:
                self._accounts[path] = Account(path, ROOTS[root])
        return self._accounts[name]

    def get(self, name: str) -> Account:
        try:
            return self._accounts[name]
        except KeyError:
            raise UnknownAccount(name) from None

    def __contains__(self, name: str) -> bool:
        return name in self._accounts

    def __len__(self) -> int:
        return len(self._accounts)

    def names(self) -> list[str]:
        return sorted(self._accounts)

    def children(self, name: str) -> list[str]:
        prefix = name + ":"
        return sorted(n for n in self._accounts if n.startswith(prefix) and ":" not in n[len(prefix):])

    def descendants(self, name: str) -> list[str]:
        """The account itself plus every account below it."""
        prefix = name + ":"
        return sorted(n for n in self._accounts if n == name or n.startswith(prefix))

    def is_leaf(self, name: str) -> bool:
        return not self.children(name)
