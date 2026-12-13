"""The finance module's published use cases: what the tools and, from outside the module, the loader and the nightly run call.

`reconcile_period` is the one place the ledger and the pure rules (`app/domains/finance/rules/reconciliation.py`) meet: it reads the tenant's ledger through the port and decides every
line up to the period's end, because a payment's meaning depends on the ones before it, and reports the ones inside the period. It writes nothing.

`hold_payment` and `release_hold` are the agent's writes, and they record, they do not execute: each re-derives the claim from the same rules before it writes (the model
names an invoice; what the rules did with it, and the amount, are not its to say), and each runs only after a person approved the tool call (Principle II). The idempotency
key is built here from the kind and the invoice, so the same decision lands once however many times it is proposed (Principle IV).

`resolve_period` is how a choice leaves the model: the period a figure is given for is the one the person named, checked against what the ledger holds, or else the tenant's open close
period, worked out here from the signed-off months. The model never picks a year. The holds export (`holds_csv`) is what the payment run reads.
"""
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from app.core.config import settings
from app.core.system_runs import valid_ref
from app.domains.finance.export import HoldRow, holds_csv
from app.domains.finance.ledger_import import (
    LedgerFileCheck as LedgerFileCheck,  # an invoice file (pattern 192), read and checked before it is stored
)
from app.domains.finance.ledger_import import (
    check_invoice_file as check_invoice_file,
)
from app.domains.finance.ports import (
    ImportResult,
    LedgerFileRefusedError,
    PendingAction,
    PeriodClosedError,
    PeriodStateError,
    PeriodUnresolvedError,
    StatementRefusedError,
    action_store,
    ledger_store,
)
from app.domains.finance.rules.ledger_files import InvoiceOptions
from app.domains.finance.rules.reconciliation import (
    BankLine,
    Decision,
    Invoice,
    InvoiceKind,
    Outcome,
    VendorDirectory,
    find_duplicate_invoices,
    invoice_states,
    reconcile,
)
from app.domains.finance.rules.statement_files import CsvOptions
from app.domains.finance.rules.statements import (
    PeriodState,
    Statement,
    chain_gaps,
    month_bounds,
    months_between,
    oldest_open_month,
    period_of,
    statement_refusal,
)
from app.domains.finance.screen_report import (
    notice_text as notice_text,  # published with the screen's use cases: what a job tells the team
)
from app.domains.finance.screen_report import report as report
from app.domains.finance.screening import (
    import_vendor_accounts as import_vendor_accounts,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.screening import list_accounts as list_accounts
from app.domains.finance.screening import (
    record_paid as record_paid,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.screening import (
    screen_file as screen_file,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.screening import (
    screen_lines as screen_lines,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.screening import (
    screen_stored as screen_stored,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.screening import (
    submit_batch as submit_batch,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.screening import (
    verify_vendor_account as verify_vendor_account,  # the payment-batch screen (pattern 190), published here with the other use cases
)
from app.domains.finance.statement_import import (
    CheckedStatement as CheckedStatement,  # a statement file (pattern 191), read and checked before it is stored
)
from app.domains.finance.statement_import import FileCheck as FileCheck
from app.domains.finance.statement_import import (
    check_statement_file as check_statement_file,
)
from app.ports.outbound import mail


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
    return invoice_states(result.all_decisions, result.invoices)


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


async def import_statement_file(
    tenant: str, name: str, raw: bytes, accounts: Mapping[str, str] | None = None, csv_options: CsvOptions | None = None
) -> tuple[FileCheck, list[ImportResult]]:
    """A statement file goes in only when every statement in it foots (`check_statement_file`): one that does not sends the whole file back and nothing is stored. The statements are then
    stored one after the other, each atomically; a refusal by the store part-way (a month already signed off, a different statement already on file for the account and day) says how many
    went in first, and importing the file again is harmless because a line is keyed by the bank's own id."""
    check = check_statement_file(name, raw, accounts, csv_options)
    if not check.ok:
        raise StatementRefusedError("; ".join(check.refusals()))
    results: list[ImportResult] = []
    for done, checked in enumerate(check.statements):
        try:
            results.append(await import_statement(tenant, checked.statement, list(checked.lines)))
        except (StatementRefusedError, PeriodClosedError) as exc:
            raise type(exc)(f"{exc} ({done} of {len(check.statements)} statements in the file were stored before this one; importing the file again is harmless)") from None
    on_file = chain_gaps(await ledger_store.get().statements(tenant))  # against every statement on file, not only this file's: a month imported out of order joins up once its neighbours are in
    return replace(check, gaps=tuple(on_file)), results


async def import_invoice_file(
    tenant: str,
    name: str,
    raw: bytes,
    vendors_name: str | None = None,
    vendors_raw: bytes | None = None,
    options: InvoiceOptions | None = None,
    *,
    strict: bool = False,
) -> tuple[LedgerFileCheck, ImportResult]:
    """The ERP's invoices come in as `import_ledger`'s do: what is new is added, one that arrives again changed is updated (the ERP owns it, and the open actions on it are listed to be rechecked),
    nothing is deleted, and a bill left out of the next export stays. A row that cannot be read is stored as excluded under `<file>#row<N>`, so a later reconciliation says a bill is missing
    from the books instead of only seeming to have no invoice for a payment. Raises `LedgerFileRefusedError` and stores nothing for a vendor entered twice (or, with `strict`, any unread row)."""
    check = check_invoice_file(name, raw, vendors_name, vendors_raw, options, strict=strict)
    if check.refusal:
        raise LedgerFileRefusedError(check.refusal)
    rejected = [(f"{name}#row{n}", name, why) for n, why in check.file.unread]
    return check, await import_ledger(tenant, check.vendors, check.file.invoices, [], rejected)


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


@dataclass(frozen=True)
class ResolvedPeriod:
    start: date
    end: date
    how: str  # in words, and shown with every figure: a person sees which period the answer is about and why

    def line(self) -> str:
        return f"Period: {self.start} to {self.end} ({self.how})."


async def resolve_period(tenant: str, start: date | None, end: date | None) -> ResolvedPeriod:
    """The period a figure is given for, decided here and not by the model. Named in the request: used as given, but only when the ledger has bank lines inside it (a period outside every line
    would answer zero with a straight face, which is how a model that guessed the year goes unnoticed). Not named: the tenant's open close period, the oldest month with bank lines that
    nobody has signed off. Raises `PeriodUnresolvedError` with what a person can act on."""
    store = ledger_store.get()
    span = await store.bank_line_span(tenant)
    if span is None:
        raise PeriodUnresolvedError("The ledger holds no bank lines for this tenant yet, so there is no period to report on.")
    if (start is None) != (end is None):
        raise PeriodUnresolvedError("Give both the first and the last day of the period, or neither: with neither, the tenant's open close period is used.")
    if start is not None and end is not None:
        if end < span[0] or start > span[1]:
            raise PeriodUnresolvedError(
                f"The ledger holds bank lines from {span[0]} to {span[1]}; nothing is dated between {start} and {end}, so a figure for it would be zero by construction. "
                "Name a period inside that range, or none to use the open close period."
            )
        return ResolvedPeriod(start, end, "the days given in the request; the ledger has bank lines inside them")
    month = oldest_open_month(span[0], span[1], await store.period_states(tenant))
    if month is None:
        raise PeriodUnresolvedError(f"Every month with bank lines, {period_of(span[0])} to {period_of(span[1])}, is signed off, so there is no open close period: name the month you want.")
    first, last = month_bounds(month)
    return ResolvedPeriod(first, last, f"the tenant's open close period, {month}: the oldest month with bank lines that nobody has signed off")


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
    """A hold is one per invoice whatever its reason."""
    return f"{kind}:{invoice_id}:{bank_line_id or '-'}"


def _refused(why: str) -> ActionOutcome:
    return ActionOutcome("refused", why=why)


async def _record(
    tenant: str,
    principal: str,
    kind: ActionKind,
    invoice: Invoice,
    bank_line_id: str | None,
    reason: str,
    amount: Decimal,
    tool_call_id: str,
    evidence: str | None = None,
) -> ActionOutcome:
    key = idempotency_key(kind.value, invoice.id, bank_line_id)
    action_id, created = await action_store.get().record_action(
        tenant, principal, kind.value, invoice.id, bank_line_id, reason, amount, invoice.currency, key, tool_call_id, evidence
    )
    return ActionOutcome("recorded" if created else "already_recorded", action_id=action_id, invoice=invoice, amount=amount)


async def _bank_change_evidence(tenant: str, mail_id: str | None) -> tuple[str | None, str | None]:
    """`(evidence, refusal)`. A claim that a vendor changed its bank details is not something the rules can re-derive, so it is backed by the vendor's email in the team mailbox: it must
    exist for this tenant and be filed as vendor billing. The model supplies a reference, never a reason it has made up."""
    ref = (mail_id or "").strip()
    if not ref or not valid_ref(ref):
        return None, (
            "A hold for changed bank details needs the vendor's email, by the reference the mail run gave (mail_id): nothing else shows the vendor asked. "
            "Without one, hold the invoice in the ERP, or have the email filed in the team mailbox first."
        )
    item = await mail.mail_store.get().item(tenant, ref)
    if item is None:
        return None, f"There is no mail item {ref} in this tenant's mailbox."
    if item.category != "vendor_billing":
        return None, f"Mail item {ref} is filed as {item.category or 'uncategorised'}, not vendor billing, so it does not show a vendor asking to be paid elsewhere."
    return f"mail:{ref}", None


async def _over_hold_cap(tenant: str, principal: str, invoice_id: str) -> str | None:
    """A refusal when this person has proposed `finance_max_holds_per_day` holds in the last 24 hours. A hold already open on this invoice is not new, so a replay is never refused by it."""
    if any(a.invoice_id == invoice_id for a in await open_actions(tenant, ActionKind.HOLD_PAYMENT.value)):
        return None
    limit = settings.finance_max_holds_per_day
    count = await action_store.get().holds_proposed_since(tenant, principal, datetime.now(UTC) - timedelta(hours=24))
    if count < limit:
        return None
    return (
        f"{count} holds were proposed in the last 24 hours and the limit is {limit}: each one stops a vendor being paid, so a person should look at them before more are added. "
        "Review the open holds with list_pending_actions, or raise FINANCE_MAX_HOLDS_PER_DAY."
    )


async def hold_payment(tenant: str, principal: str, invoice_id: str, reason: str, tool_call_id: str, mail_id: str | None = None) -> ActionOutcome:
    """Records that an invoice must not be paid yet. A hold only blocks. `likely_duplicate` needs the rules to see the invoice as a later copy of another; the lowest-numbered
    entry of a group is the original and is never held for that reason. `bank_details_changed` needs the vendor's email (`mail_id`), kept as the hold's evidence. A person who proposes
    more than `finance_max_holds_per_day` in a day is refused: a runaway model, or one that was fed a hostile message, would otherwise stop every vendor's payment."""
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
    evidence = None
    if reason == "bank_details_changed":
        evidence, why = await _bank_change_evidence(tenant, mail_id)
        if why is not None:
            return _refused(why)
    capped = await _over_hold_cap(tenant, principal, invoice_id)
    if capped is not None:
        return _refused(capped)
    return await _record(tenant, principal, ActionKind.HOLD_PAYMENT, invoice, None, reason, owed, tool_call_id, evidence)


RELEASE_REASON_MAX = 300


@dataclass(frozen=True)
class ReleaseOutcome:
    status: Literal["released", "refused"]
    why: str = ""
    action_ids: tuple[int, ...] = ()
    invoice_id: str = ""
    amount: Decimal | None = None
    currency: str = ""


async def release_hold(tenant: str, principal: str, invoice_id: str, why: str) -> ReleaseOutcome:
    """Lifts the hold on an invoice, so the next payment run can pay it. The model supplies the invoice and a sentence; that there is an open hold, and what it covered, are read from the
    store. Releasing pays nothing and is not a rule's to decide, so the person who approves the call is the check (Principle II); the sentence is kept with who released it, and the hold's
    idempotency key is freed so a later reason can hold the invoice again."""
    note = " ".join(why.split())
    if not note:
        return ReleaseOutcome("refused", why="A release says why: the sentence is kept with the hold, so the next person knows what changed.")
    if len(note) > RELEASE_REASON_MAX:
        return ReleaseOutcome("refused", why=f"The reason is {len(note)} characters; keep it to {RELEASE_REASON_MAX}.")
    holds = [a for a in await open_actions(tenant, ActionKind.HOLD_PAYMENT.value) if a.invoice_id == invoice_id]
    if not holds:
        return ReleaseOutcome("refused", why=f"There is no open hold on invoice {invoice_id}; list_pending_actions shows the holds that are open.")
    ids = await action_store.get().release_holds(tenant, invoice_id, principal, note)
    if not ids:
        return ReleaseOutcome("refused", why=f"The hold on invoice {invoice_id} was released by someone else a moment ago.")
    return ReleaseOutcome("released", action_ids=tuple(ids), invoice_id=invoice_id, amount=holds[0].amount, currency=holds[0].currency)


async def open_actions(tenant: str, kind: str | None = None) -> list[PendingAction]:
    """The open ones, oldest first; `kind` narrows to one kind."""
    return await action_store.get().open_actions(tenant, kind)


async def held_invoice_ids(tenant: str) -> frozenset[str]:
    """The invoices the payment run must skip: one id per open hold. The in-process read; `holds_csv` is the same set as a file for a run that is another system."""
    return frozenset(a.invoice_id for a in await open_actions(tenant, ActionKind.HOLD_PAYMENT.value))


async def holds_export(tenant: str) -> str:
    """The open holds as a CSV file for the payment run (`export.HOLDS_HEADER`), oldest first. It reads what a person approved and changes nothing."""
    by_id = {inv.id: inv for inv in await ledger_store.get().invoices(tenant)}
    rows = []
    for a in await open_actions(tenant, ActionKind.HOLD_PAYMENT.value):
        inv = by_id.get(a.invoice_id)
        rows.append(HoldRow(a.id, a.invoice_id, inv.number if inv else "", inv.vendor if inv else "", a.amount, a.currency, a.reason, a.evidence, a.proposed_by, a.created_at))
    return holds_csv(rows)
