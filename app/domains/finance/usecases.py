"""The finance module's published use cases: what the tools and, from outside the module, the loader and the nightly run call.

`reconcile_period` is the one place the ledger and the pure rules (`app/core/reconciliation.py`) meet: it reads the tenant's ledger through the port and decides every
line up to the period's end, because a payment's meaning depends on the ones before it, and reports the ones inside the period. Nothing here writes.
"""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.reconciliation import (
    BankLine,
    Decision,
    Invoice,
    Outcome,
    VendorDirectory,
    find_duplicate_invoices,
    reconcile,
)
from app.domains.finance.ports import ledger_store


@dataclass(frozen=True)
class PeriodResult:
    start: date
    end: date
    decisions: tuple[Decision, ...]  # the lines posted inside the period, in posting order
    lines: Mapping[str, BankLine]  # every line up to `end`, by id
    all_decisions: tuple[Decision, ...]  # every line up to `end`: what an invoice's balance is read from
    invoices: tuple[Invoice, ...]
    vendors: VendorDirectory
    rejected: tuple[tuple[str, str, str], ...]  # not dated: a row that could not be read has no day

    def in_period(self, outcome: Outcome | None = None) -> list[Decision]:
        return [d for d in self.decisions if outcome is None or d.outcome == outcome]

    def duplicate_invoices(self) -> list[tuple[Invoice, ...]]:
        return find_duplicate_invoices(self.invoices)


async def reconcile_period(tenant: str, start: date, end: date) -> PeriodResult:
    store = ledger_store.get()
    vendors = VendorDirectory(await store.vendor_names(tenant))
    invoices = await store.invoices(tenant)
    lines = await store.bank_lines(tenant, end)
    decided = reconcile(lines, invoices, vendors)
    by_id = {ln.id: ln for ln in lines}
    inside = tuple(d for d in decided if start <= by_id[d.line_id].posted <= end)
    return PeriodResult(start, end, inside, by_id, tuple(decided), tuple(invoices), vendors, tuple(await store.rejected_rows(tenant)))


def amount_by_currency(result: PeriodResult, decisions: Sequence[Decision]) -> dict[str, Decimal]:
    """The lines' amounts added up per currency, here and not by the model: amounts in two currencies are never added together."""
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for d in decisions:
        line = result.lines[d.line_id]
        totals[line.currency] += line.amount
    return dict(sorted(totals.items()))


def invoice_balances(result: PeriodResult) -> dict[str, tuple[str, Decimal]]:
    """`invoice id -> (settled | partial | open, still owed)` after every line up to the period's end."""
    owed = {inv.id: (inv.amount) for inv in result.invoices}
    state = {inv.id: "open" for inv in result.invoices}
    for d in result.all_decisions:
        for invoice_id in d.invoice_ids:
            if d.outcome in (Outcome.MATCHED, Outcome.FEE_NETTED):
                state[invoice_id], owed[invoice_id] = "settled", Decimal(0)
            elif d.outcome is Outcome.PARTIAL and d.residual is not None:
                state[invoice_id], owed[invoice_id] = "partial", d.residual
    return {inv_id: (state[inv_id], owed[inv_id]) for inv_id in state}


async def load_ledger(
    tenant: str,
    vendors: Mapping[str, Sequence[str]],
    invoices: Sequence[Invoice],
    lines: Sequence[BankLine],
    rejected: Sequence[tuple[str, str, str]],
) -> None:
    """The loader's way in (a script today, an ERP integration later): the tenant's ledger is replaced whole, so a rerun leaves the same rows."""
    VendorDirectory(vendors)  # an alias listed under two vendors is refused here, not found by a wrong match later
    await ledger_store.get().replace_ledger(tenant, vendors, invoices, lines, rejected)
