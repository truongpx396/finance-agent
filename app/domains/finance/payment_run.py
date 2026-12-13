"""The payment run, as the finance module takes it (docs/TOOL_PATTERNS.md 198): the invoices a person named, screened, and only the clean ones written to a bank file.

What decides is `rules/payment_run.py` (which invoices, which account, the file) and `rules/payment_screen.py` (every line is screened exactly as a batch from anywhere else is, with the open holds). This is where
they meet the ledger and the object store: the owed amounts, the vendors' accounts on file, the invoices still waiting in an earlier run, and the file's place in the store. The model supplies invoice ids or a
due date; nothing it says reaches an amount, an account, the paying account or the file. The run pays nothing: a person uploads the file and the client's signatory approves it in the bank.
"""
import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from app.core.config import settings
from app.domains.finance import screening
from app.domains.finance.ports import (
    StoredRun,
    ledger_store,
    payment_run_store,
    payment_screen_store,
)
from app.domains.finance.rules.payment_run import (
    MAX_LINES,
    LeftOut,
    RunLine,
    candidates,
    lines_to_screen,
    parse_payer_accounts,
    render_pain001,
    run_id,
    split,
    totals,
)
from app.domains.finance.rules.reconciliation import (
    VendorDirectory,
    invoice_states,
    reconcile,
)
from app.ports.outbound import storage

MAX_IDS = 100


@dataclass(frozen=True)
class RunOutcome:
    status: Literal["prepared", "already_prepared", "nothing_to_pay", "refused"]
    why: str = ""  # a refusal's reason, in words a person can act on
    run_id: str = ""
    file_key: str = ""
    execute_on: date | None = None
    lines: tuple[RunLine, ...] = ()
    left_out: tuple[LeftOut, ...] = ()

    @property
    def totals(self) -> dict[str, Decimal]:
        return totals(self.lines)


def _refused(why: str) -> RunOutcome:
    return RunOutcome("refused", why=why)


async def prepare_run(tenant: str, principal: str, invoice_ids: Sequence[str], due_by: date | None, *, now: datetime | None = None) -> RunOutcome:
    """Writes the bank file for the invoices asked for (by id, or every bill due on or before `due_by`) and keeps the run. Only the lines the screen finds clean are in it; every other invoice is left out
    with the reason. Raises nothing for a run with nothing clean: the outcome says so and no file is written."""
    when = now or datetime.now(UTC)
    ids = list(dict.fromkeys(i.strip() for i in invoice_ids if i.strip()))
    if not ids and due_by is None:
        return _refused("Say which invoices to pay (their ids, as a tool printed them) or the day they are due by: a run does not pay everything that is open.")
    if len(ids) > MAX_IDS:
        return _refused(f"{len(ids)} invoices were named; a run takes up to {MAX_IDS}. Split it.")
    if not settings.finance_payer_name.strip() or not settings.finance_payer_accounts.strip():
        return _refused("No paying account is set up: an operator sets FINANCE_PAYER_NAME and FINANCE_PAYER_ACCOUNTS. The agent never names the account the money leaves from.")
    try:
        payers = parse_payer_accounts(settings.finance_payer_accounts)
    except ValueError as exc:
        return _refused(str(exc))

    store = ledger_store.get()
    vendors = VendorDirectory(await store.vendor_names(tenant))
    invoices = await store.invoices(tenant)
    span = await store.bank_line_span(tenant)
    decided = reconcile(await store.bank_lines(tenant, span[1]), invoices, vendors) if span else []
    owed = invoice_states(decided, invoices)
    accounts = await payment_screen_store.get().known_accounts(tenant)
    waiting = await payment_run_store.get().in_flight(tenant, when - timedelta(days=settings.finance_run_wait_days))
    payees = {vendor: names[0] for vendor, names in (await store.vendor_names(tenant)).items() if names}

    chosen, left = candidates(invoices, owed, ids=ids, due_by=due_by, in_flight=waiting)
    if len(chosen) > MAX_LINES:
        return _refused(f"{len(chosen)} payments is more than a run takes ({MAX_LINES}): name fewer invoices or an earlier due date.")
    lines, for_line, unplaceable = lines_to_screen(chosen, owed, accounts, payees, payers)
    left += unplaceable
    verdict = await screening.screen_lines(tenant, lines, ()) if lines else None
    execute_on = (when + timedelta(days=1)).date()
    clean: list[RunLine] = []
    if verdict is not None:
        clean, screened_out = split(for_line, lines, verdict, execute_on)
        left += screened_out
    if not clean:
        return RunOutcome("nothing_to_pay", why="Nothing passed the screen, so no file was written.", left_out=tuple(left))

    run = run_id(clean, execute_on)
    file_key = f"{settings.finance_drop_prefix.strip('/')}/outbox/run-{run}.xml"
    xml = render_pain001(clean, payer_name=settings.finance_payer_name, payers=payers, created=when, execute_on=execute_on)
    await asyncio.to_thread(storage.object_store.get().upload_bytes, file_key, xml.encode("utf-8"), "application/xml")  # the same run is the same bytes, so a repeat writes the same file
    stored = StoredRun(run, principal, when, execute_on, file_key, tuple(clean), tuple(left))
    new = await payment_run_store.get().record_run(tenant, stored)
    return RunOutcome("prepared" if new else "already_prepared", run_id=run, file_key=file_key, execute_on=execute_on, lines=tuple(clean), left_out=tuple(left))
