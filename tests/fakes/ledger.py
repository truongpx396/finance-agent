"""A fake for `LedgerStore` (`app/domains/finance/ports.py`): each tenant's ledger in memory, read with the same scoping as the SQL (the tenant's rows, lines up to a day)."""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from app.core.reconciliation import BankLine, Invoice


@dataclass
class _Ledger:
    vendors: dict[str, list[str]] = field(default_factory=dict)
    invoices: list[Invoice] = field(default_factory=list)
    lines: list[BankLine] = field(default_factory=list)
    rejected: list[tuple[str, str, str]] = field(default_factory=list)


class InMemoryLedgerStore:
    def __init__(self) -> None:
        self.tenants: dict[str, _Ledger] = defaultdict(_Ledger)

    @classmethod
    def seeded(cls, tenant: str) -> "InMemoryLedgerStore":
        """The seeded sample month (`scripts/tools/finance_sample.py`) already loaded for `tenant`: what an eval world and a demo read."""
        from scripts.tools.finance_sample import (
            VENDORS,
            run,
        )

        sample, cleaned, _ = run()
        store = cls()
        store.tenants[tenant] = _Ledger(
            {vendor: list(names) for vendor, (names, _) in VENDORS.items()},
            list(sample.invoices),
            [ln for c in cleaned for ln in c.lines],
            [(row_id, c.source, why) for c in cleaned for row_id, why in c.rejected],
        )
        return store

    async def vendor_names(self, tenant: str) -> dict[str, list[str]]:
        return {vendor: list(names) for vendor, names in self.tenants[tenant].vendors.items()}

    async def invoices(self, tenant: str) -> list[Invoice]:
        return sorted(self.tenants[tenant].invoices, key=lambda inv: inv.id)

    async def bank_lines(self, tenant: str, until: date) -> list[BankLine]:
        return sorted((ln for ln in self.tenants[tenant].lines if ln.posted <= until), key=lambda ln: (ln.posted, ln.id))

    async def rejected_rows(self, tenant: str) -> list[tuple[str, str, str]]:
        return sorted(self.tenants[tenant].rejected)

    async def replace_ledger(
        self,
        tenant: str,
        vendors: Mapping[str, Sequence[str]],
        invoices: Sequence[Invoice],
        lines: Sequence[BankLine],
        rejected: Sequence[tuple[str, str, str]],
    ) -> None:
        self.tenants[tenant] = _Ledger({v: list(n) for v, n in vendors.items()}, list(invoices), list(lines), list(rejected))
