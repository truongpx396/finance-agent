"""The finance module's published use cases: what the tools and, from outside the module, the loader and the nightly run call.

`reconcile_period` is the one place the ledger and the pure rules (`app/core/reconciliation.py`) meet: it reads the tenant's ledger through the port and decides every
line up to the period's end, because a payment's meaning depends on the ones before it, and reports the ones inside the period. It writes nothing.

`post_match` and `hold_payment` are the only writes, and they record, they do not execute: each re-derives the claim from the same rules before it writes (the model names an
invoice and a line; what the rules did with them, and the amount, are not its to say), and each runs only after a person approved the tool call (Principle II). The idempotency
key is built here from the kind, the invoice and the line, so the same decision lands once however many times it is proposed (Principle IV).
"""
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from app.core.reconciliation import (
    BankLine,
    Decision,
    Invoice,
    InvoiceKind,
    Outcome,
    VendorDirectory,
    find_duplicate_invoices,
    reconcile,
)
from app.core.statements import (
    PeriodState,
    Statement,
    months_between,
    period_of,
    statement_refusal,
)
from app.domains.finance.ports import (
    ImportResult,
    PendingAction,
    PeriodStateError,
    StatementRefusedError,
    action_store,
    ledger_store,
)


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
    """`invoice id -> (settled | partial | open, still owed)` after every line up to the period's end. A credit note is not here: it is not owed, and nothing is paid against it."""
    payable = [inv for inv in result.invoices if inv.kind is InvoiceKind.INVOICE]
    owed = {inv.id: (inv.amount) for inv in payable}
    state = {inv.id: "open" for inv in payable}
    for d in result.all_decisions:
        for invoice_id in d.invoice_ids:
            if d.outcome in (Outcome.MATCHED, Outcome.FEE_NETTED):
                state[invoice_id], owed[invoice_id] = "settled", Decimal(0)
            elif d.outcome is Outcome.PARTIAL and d.residual is not None:
                state[invoice_id], owed[invoice_id] = "partial", d.residual
    return {inv_id: (state[inv_id], owed[inv_id]) for inv_id in state}


async def import_ledger(
    tenant: str,
    vendors: Mapping[str, Sequence[str]],
    invoices: Sequence[Invoice],
    lines: Sequence[BankLine],
    rejected: Sequence[tuple[str, str, str]],
) -> ImportResult:
    """The way a real statement or ERP export comes in: it adds what is new and deletes nothing, so a rerun, or an export that overlaps the last one, adds nothing twice and an
    open action never loses the row it points at. An alias already stored under one vendor and now offered under another is refused, as inside one batch (`VendorDirectory`)."""
    store = ledger_store.get()
    merged = {vendor: list(names) for vendor, names in (await store.vendor_names(tenant)).items()}
    for vendor, names in vendors.items():
        merged.setdefault(vendor, []).extend(name for name in names if name not in merged[vendor])
    VendorDirectory(merged)
    return await store.import_ledger(tenant, vendors, invoices, lines, rejected)


async def import_statement(
    tenant: str, statement: Statement, lines: Sequence[BankLine], unreadable: Sequence[tuple[str, str, str]] = ()
) -> ImportResult:
    """A bank statement comes in only if its lines explain its balances exactly (`statement_refusal`: opening plus the lines' movement equals closing, every line on its account,
    currency and days, no row that could not be read). One that does not is refused whole, with the reason, and nothing is stored: a month reconciled on a file with a line missing
    is reconciled on sand. The lines then go in as `import_ledger`'s do (idempotent on the bank's ids), with the statement's balances kept as the proof it was checked."""
    reason = statement_refusal(statement, lines, len(unreadable))
    if reason is not None:
        raise StatementRefusedError(reason)
    return await ledger_store.get().import_statement(tenant, statement, lines)


_MONTH = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")


async def set_period_state(tenant: str, period: str, target: PeriodState, changed_by: str) -> None:
    """A person's step on a month's sign-off (open, reconciled, locked), with who took it. Not a tool of the agent: signing off is a person's act, so the model has no way to do it."""
    if not _MONTH.match(period):
        raise PeriodStateError(f"{period!r} is not a month written YYYY-MM")
    if not changed_by.strip():
        raise PeriodStateError("a change of state records who made it")
    await ledger_store.get().set_period_state(tenant, period, target.value, changed_by.strip())


async def signed_off_months(tenant: str) -> dict[str, str]:
    """`month -> reconciled | locked` for every month a person has signed off; a month not listed is open."""
    return await ledger_store.get().period_states(tenant)


async def month_states(tenant: str, first: date, last: date) -> list[tuple[str, str]]:
    """Each month a range touches and its state; a month nobody signed off is open."""
    stored = await ledger_store.get().period_states(tenant)
    return [(month, stored.get(month, PeriodState.OPEN.value)) for month in months_between(first, last)]


async def load_ledger(
    tenant: str,
    vendors: Mapping[str, Sequence[str]],
    invoices: Sequence[Invoice],
    lines: Sequence[BankLine],
    rejected: Sequence[tuple[str, str, str]],
) -> None:
    """The development loader's way in: the tenant's ledger is replaced whole, so a rerun leaves the same rows. Refused while an open action points at a row the new ledger lacks
    (`LedgerInUseError`); real data comes in through `import_ledger`."""
    VendorDirectory(vendors)  # an alias listed under two vendors is refused here, not found by a wrong match later
    await ledger_store.get().replace_ledger(tenant, vendors, invoices, lines, rejected)


class ActionKind(StrEnum):
    POST_MATCH = "post_match"
    HOLD_PAYMENT = "hold_payment"


HOLD_REASONS = ("likely_duplicate", "bank_details_changed")


@dataclass(frozen=True)
class ActionOutcome:
    status: Literal["recorded", "already_recorded", "refused"]
    why: str = ""  # a refusal's reason, in words a person can act on; never text copied from a bank row
    action_id: int | None = None
    invoice: Invoice | None = None
    amount: Decimal | None = None  # what the action covers, from the ledger, never from the model


def idempotency_key(kind: str, invoice_id: str, bank_line_id: str | None = None) -> str:
    """A hold is one per invoice whatever its reason; a match is one per invoice and line."""
    return f"{kind}:{invoice_id}:{bank_line_id or '-'}"


def _refused(why: str) -> ActionOutcome:
    return ActionOutcome("refused", why=why)


async def _record(
    tenant: str, principal: str, kind: ActionKind, invoice: Invoice, bank_line_id: str | None, reason: str, amount: Decimal, tool_call_id: str
) -> ActionOutcome:
    key = idempotency_key(kind.value, invoice.id, bank_line_id)
    action_id, created = await action_store.get().record_action(
        tenant, principal, kind.value, invoice.id, bank_line_id, reason, amount, invoice.currency, key, tool_call_id
    )
    return ActionOutcome("recorded" if created else "already_recorded", action_id=action_id, invoice=invoice, amount=amount)


async def post_match(tenant: str, principal: str, invoice_id: str, bank_line_id: str, tool_call_id: str) -> ActionOutcome:
    """Records that a bank line settles an invoice, when the rules decided exactly that. A part-payment, a duplicate and an unplaced line are a person's to resolve, not to post."""
    today = datetime.now(UTC).date()
    result = await reconcile_period(tenant, today, today)
    invoice = next((i for i in result.invoices if i.id == invoice_id), None)
    if invoice is None:
        return _refused(f"There is no invoice {invoice_id} in this tenant's ledger.")
    decision = next((d for d in result.all_decisions if d.line_id == bank_line_id), None)
    if decision is None:
        return _refused(f"There is no bank line {bank_line_id} in this tenant's ledger.")
    if invoice_id not in decision.invoice_ids:
        return _refused(f"The rules did not pair bank line {bank_line_id} with invoice {invoice_id}.")
    if decision.outcome not in (Outcome.MATCHED, Outcome.FEE_NETTED):
        return _refused(f"The rules placed bank line {bank_line_id} as {decision.outcome.value}, which is not a match to post; a person resolves it.")
    month = period_of(result.lines[bank_line_id].posted)
    state = (await ledger_store.get().period_states(tenant)).get(month, PeriodState.OPEN.value)
    if state != PeriodState.OPEN.value:
        return _refused(f"Bank line {bank_line_id} is dated in {month}, which is {state}: a signed-off month does not change, so nothing is posted to it.")
    return await _record(tenant, principal, ActionKind.POST_MATCH, invoice, bank_line_id, decision.outcome.value, invoice.amount, tool_call_id)


async def hold_payment(tenant: str, principal: str, invoice_id: str, reason: str, tool_call_id: str) -> ActionOutcome:
    """Records that an invoice must not be paid yet. A hold only blocks. `likely_duplicate` needs the rules to see the invoice as a later copy of another; the lowest-numbered
    entry of a group is the original and is never held for that reason."""
    if reason not in HOLD_REASONS:
        return _refused(f"A hold's reason is one of {', '.join(HOLD_REASONS)}.")
    today = datetime.now(UTC).date()
    result = await reconcile_period(tenant, today, today)
    invoice = next((i for i in result.invoices if i.id == invoice_id), None)
    if invoice is None:
        return _refused(f"There is no invoice {invoice_id} in this tenant's ledger.")
    if invoice.kind is InvoiceKind.CREDIT_NOTE:
        return _refused(f"{invoice_id} is a credit note, not a bill: there is nothing to pay on it, so a hold would block nothing.")
    state, owed = invoice_balances(result)[invoice_id]
    if state == "settled":
        return _refused(f"Invoice {invoice_id} is already settled, so a hold would block nothing; if it was paid twice, find_duplicate_payments shows it.")
    if reason == "likely_duplicate":
        group = next((g for g in result.duplicate_invoices() if any(i.id == invoice_id for i in g)), None)
        if group is None:
            return _refused(f"The rules do not see invoice {invoice_id} as a copy of another invoice.")
        if group[0].id == invoice_id:
            return _refused(f"Invoice {invoice_id} is the original of its group; hold the later copies: {', '.join(i.id for i in group[1:])}.")
    return await _record(tenant, principal, ActionKind.HOLD_PAYMENT, invoice, None, reason, owed, tool_call_id)


async def open_actions(tenant: str, kind: str | None = None) -> list[PendingAction]:
    """The open ones, oldest first; `kind` narrows to one kind."""
    return await action_store.get().open_actions(tenant, kind)
