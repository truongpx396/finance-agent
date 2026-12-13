"""The finance ledger's import and its guard against a REAL Postgres (app/domains/finance/store.py, postgres-init/39-finance-ledger.sql and 40-finance-actions.sql).

The fake-cursor tests pin the statements and tests/fakes/ledger.py copies the rules; this runs them: `ON CONFLICT` keeping a posted bank line, the `xmax` test that tells an
inserted invoice from an updated one, and the open-action check that shares a transaction with the delete. Self-skips (never fails) without Docker, like every `integration` test."""
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
from psycopg import errors as pg_errors

from app.domains.finance import store
from app.domains.finance.ports import (
    LedgerInUseError,
    PeriodClosedError,
    PeriodStateError,
    StatementRefusedError,
    StoredBatch,
)
from app.domains.finance.rules.payment_screen import BatchLine, KnownAccount
from app.domains.finance.rules.reconciliation import (
    BankLine,
    Direction,
    Invoice,
    InvoiceKind,
)
from app.domains.finance.rules.statements import Statement
from tests.containers import ensure_postgres
from tests.integration.schema_reapply import reapply

pytestmark = pytest.mark.integration

VENDORS = {"acme": ["Acme Corp"]}
INV = Invoice("ERP-1", "acme", "INV-0001", Decimal("100.00"), "USD")
LINE = BankLine("B-1", date(2026, 11, 2), Decimal("100.00"), "USD", "INV-0001", "ACME CORP")


@pytest.fixture
def appdata_url() -> str:
    return ensure_postgres()["appdata_database_url"]  # a sync fixture: the helper runs its own loop


@pytest.fixture
async def ledger(monkeypatch, appdata_url):
    for script in ("39-finance-ledger.sql", "40-finance-actions.sql", "42-finance-ledger-dimensions.sql", "43-finance-statements-and-periods.sql", "44-finance-actions-lifecycle.sql", "45-finance-payment-screen.sql"):
        await reapply(appdata_url, script)  # the cached container may predate them; twice is safe

    @asynccontextmanager
    async def get_connection():
        async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
            yield conn

    monkeypatch.setattr(store, "get_connection", get_connection)
    return store


def _tenant() -> str:
    return f"t-{uuid.uuid4().hex}"


async def _open_action(ledger, tenant: str, invoice_id: str, line_id: str | None = None) -> int:
    action_id, created = await ledger.record_action(
        tenant, "agent", "hold_payment", invoice_id, line_id, "likely_duplicate", Decimal("100.00"), "USD", f"hold:{invoice_id}:{line_id}", f"call-{uuid.uuid4().hex}"
    )
    assert created
    return action_id


async def test_importing_the_same_statement_twice_leaves_one_row_of_each(ledger):
    tenant = _tenant()

    first = await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    again = await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])

    assert (first.lines_added, first.invoices_added) == (1, 1)
    assert (again.lines_added, again.lines_unchanged, again.lines_conflicting, again.invoices_added, again.invoices_unchanged) == (0, 1, (), 0, 1)
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [LINE]
    assert await ledger.invoices(tenant) == [INV]


async def test_a_posted_line_that_arrives_with_another_amount_is_kept_and_reported(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [], [LINE], [])
    rewritten = BankLine("B-1", date(2026, 11, 2), Decimal("999.00"), "USD", "INV-0001", "ACME CORP")

    result = await ledger.import_ledger(tenant, VENDORS, [], [rewritten], [])

    assert result.lines_conflicting == ("B-1",)
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [LINE]


async def test_a_changed_invoice_is_updated_and_the_open_action_on_it_is_listed_to_recheck(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [], [])
    action = await _open_action(ledger, tenant, "ERP-1")
    corrected = Invoice("ERP-1", "acme", "INV-0001", Decimal("120.00"), "USD")

    result = await ledger.import_ledger(tenant, VENDORS, [corrected], [], [])

    assert (result.invoices_added, result.invoices_changed, result.actions_to_recheck) == (0, ("ERP-1",), (action,))
    assert await ledger.invoices(tenant) == [corrected]


async def test_an_alias_is_never_moved_to_another_vendor_by_an_import(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [], [], [])

    await ledger.import_ledger(tenant, {"initech": ["Acme Corp"]}, [], [], [])

    assert await ledger.vendor_names(tenant) == VENDORS


async def test_a_row_that_read_badly_before_and_reads_now_is_no_longer_excluded(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [], [], [("B-1", "bank_a", "amount is missing")])
    assert await ledger.rejected_rows(tenant) == [("B-1", "bank_a", "amount is missing")]

    await ledger.import_ledger(tenant, VENDORS, [], [LINE], [])

    assert await ledger.rejected_rows(tenant) == []


async def test_replace_refuses_and_changes_nothing_while_an_open_action_points_at_a_row_it_would_remove(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    action = await _open_action(ledger, tenant, "ERP-1", "B-1")

    with pytest.raises(LedgerInUseError, match=str(action)):
        await ledger.replace_ledger(tenant, VENDORS, [], [], [])

    assert await ledger.invoices(tenant) == [INV]
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [LINE]


async def test_replace_goes_ahead_when_every_row_an_open_action_points_at_is_still_there(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    await _open_action(ledger, tenant, "ERP-1", "B-1")
    extra = Invoice("ERP-2", "acme", "INV-0002", Decimal("5.00"), "USD")

    await ledger.replace_ledger(tenant, VENDORS, [INV, extra], [LINE], [])

    assert [i.id for i in await ledger.invoices(tenant)] == ["ERP-1", "ERP-2"]


async def test_a_closed_action_does_not_hold_a_replacement_back(ledger, appdata_url):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [], [])
    action = await _open_action(ledger, tenant, "ERP-1")
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        await conn.execute("UPDATE fin_pending_actions SET status = 'released' WHERE id = %s AND tenant = %s", [action, tenant])

    await ledger.replace_ledger(tenant, VENDORS, [], [], [])

    assert await ledger.invoices(tenant) == []


async def test_one_tenants_import_touches_none_of_anothers_rows_with_the_same_ids(ledger):
    mine, other = _tenant(), _tenant()
    await ledger.import_ledger(other, VENDORS, [INV], [LINE], [])

    result = await ledger.import_ledger(mine, VENDORS, [INV], [LINE], [])

    assert (result.lines_added, result.invoices_added) == (1, 1), "the same ids in another tenant are new rows here, not conflicts"
    await ledger.replace_ledger(mine, VENDORS, [], [], [])
    assert await ledger.invoices(other) == [INV] and await ledger.bank_lines(other, date(2026, 12, 31)) == [LINE]


async def test_direction_account_kind_and_dates_survive_a_round_trip_through_the_columns(ledger):
    tenant = _tenant()
    refund = BankLine("B-9", date(2026, 11, 9), Decimal("75.00"), "EUR", "REFUND", "ACME CORP", Direction.IN, "ops-eur")
    credit = Invoice("CN-1", "acme", "CN-0001", Decimal("300.00"), "EUR", InvoiceKind.CREDIT_NOTE, date(2026, 11, 3), date(2026, 12, 3))

    await ledger.import_ledger(tenant, VENDORS, [credit], [refund], [])

    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [refund]
    assert await ledger.invoices(tenant) == [credit]


async def test_a_row_written_the_old_way_reads_as_a_payment_out_on_the_main_account_of_a_plain_invoice(ledger, appdata_url):
    tenant = _tenant()
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:  # the columns this script added are not named: what a row from before it looks like
        await conn.execute("INSERT INTO fin_bank_lines (tenant, id, posted, amount, currency, memo, counterparty) VALUES (%s, 'old', %s, 5, 'USD', 'm', 'c')", [tenant, date(2026, 11, 1)])
        await conn.execute("INSERT INTO fin_invoices (tenant, id, vendor, number, amount, currency) VALUES (%s, 'ERP-old', 'acme', 'INV-1', 5, 'USD')", [tenant])

    [line] = await ledger.bank_lines(tenant, date(2026, 12, 31))
    [invoice] = await ledger.invoices(tenant)

    assert (line.direction, line.account) == (Direction.OUT, "main")
    assert (invoice.kind, invoice.issued, invoice.due) == (InvoiceKind.INVOICE, None, None)


async def test_the_database_refuses_a_direction_or_a_kind_it_does_not_know_and_a_signed_amount(ledger, appdata_url):
    tenant = _tenant()
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        with pytest.raises(pg_errors.CheckViolation):
            await conn.execute("INSERT INTO fin_bank_lines (tenant, id, posted, amount, currency, memo, counterparty, direction) VALUES (%s, 'x', %s, 5, 'USD', 'm', 'c', 'sideways')", [tenant, date(2026, 11, 1)])
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        with pytest.raises(pg_errors.CheckViolation):
            await conn.execute("INSERT INTO fin_invoices (tenant, id, vendor, number, amount, currency, kind) VALUES (%s, 'x', 'acme', 'n', 5, 'USD', 'refund')", [tenant])
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        with pytest.raises(pg_errors.CheckViolation):
            await conn.execute("INSERT INTO fin_bank_lines (tenant, id, posted, amount, currency, memo, counterparty) VALUES (%s, 'neg', %s, -5, 'USD', 'm', 'c')", [tenant, date(2026, 11, 1)])


async def test_a_line_id_that_arrives_again_on_another_account_is_reported_not_stored_twice(ledger):
    tenant = _tenant()
    main = BankLine("1", date(2026, 11, 2), Decimal("10.00"), "USD", "m", "ACME CORP")
    await ledger.import_ledger(tenant, VENDORS, [], [main], [])

    result = await ledger.import_ledger(tenant, VENDORS, [], [BankLine("1", date(2026, 11, 2), Decimal("10.00"), "USD", "m", "ACME CORP", Direction.OUT, "ops-usd")], [])

    assert result.lines_conflicting == ("1",)
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [main]


async def test_a_changed_due_date_updates_the_invoice(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [Invoice("ERP-1", "acme", "INV-1", Decimal("5.00"), "USD", due=date(2026, 12, 1))], [], [])
    moved = Invoice("ERP-1", "acme", "INV-1", Decimal("5.00"), "USD", due=date(2026, 12, 15))

    result = await ledger.import_ledger(tenant, VENDORS, [moved], [], [])

    assert result.invoices_changed == ("ERP-1",)
    assert await ledger.invoices(tenant) == [moved]


NOV = Statement("main", "USD", date(2026, 11, 1), date(2026, 11, 30), Decimal("1000.00"), Decimal("900.00"))


async def _events(appdata_url: str, tenant: str) -> list[tuple[str, str, str, str]]:
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        cur = await conn.execute("SELECT period, from_state, to_state, changed_by FROM fin_period_events WHERE tenant = %s ORDER BY id", [tenant])
        return list(await cur.fetchall())


async def test_a_statement_is_stored_with_its_lines_and_the_same_one_again_changes_nothing(ledger):
    tenant = _tenant()

    first = await ledger.import_statement(tenant, NOV, [LINE])
    again = await ledger.import_statement(tenant, NOV, [LINE])

    assert (first.lines_added, again.lines_added, again.lines_unchanged) == (1, 0, 1)
    assert await ledger.statements(tenant) == [NOV]


async def test_a_restated_statement_is_refused_and_its_lines_are_not_kept_either(ledger):
    tenant = _tenant()
    await ledger.import_statement(tenant, NOV, [LINE])
    restated = Statement("main", "USD", NOV.start, NOV.end, NOV.opening, Decimal("899.00"))
    extra = BankLine("B-2", date(2026, 11, 3), Decimal("1.00"), "USD", "m", "c")

    with pytest.raises(StatementRefusedError, match="does not restate"):
        await ledger.import_statement(tenant, restated, [LINE, extra])

    assert await ledger.statements(tenant) == [NOV]
    assert [ln.id for ln in await ledger.bank_lines(tenant, date(2026, 12, 31))] == ["B-1"], "the refusal rolled the whole import back"


async def test_a_month_goes_through_its_steps_with_every_step_kept_and_a_repeat_adds_no_event(ledger, appdata_url):
    tenant = _tenant()

    await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")
    await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")
    await ledger.set_period_state(tenant, "2026-11", "open", "maya")
    await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")
    await ledger.set_period_state(tenant, "2026-11", "locked", "sam")

    assert await ledger.period_states(tenant) == {"2026-11": "locked"}
    assert await _events(appdata_url, tenant) == [
        ("2026-11", "open", "reconciled", "maya"),
        ("2026-11", "reconciled", "open", "maya"),
        ("2026-11", "open", "reconciled", "maya"),
        ("2026-11", "reconciled", "locked", "sam"),
    ]
    with pytest.raises(PeriodStateError, match="final"):
        await ledger.set_period_state(tenant, "2026-11", "open", "maya")


async def test_the_database_refuses_a_month_that_is_not_a_month_or_a_state_it_does_not_know(ledger, appdata_url):
    tenant = _tenant()
    for period, state in (("2026-13", "reconciled"), ("Nov 2026", "reconciled"), ("2026-11", "approved")):
        async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
            with pytest.raises(pg_errors.CheckViolation):
                await conn.execute("INSERT INTO fin_periods (tenant, period, state, changed_by) VALUES (%s, %s, %s, 'x')", [tenant, period, state])


async def test_a_signed_off_month_refuses_a_new_line_and_writes_nothing_and_takes_a_line_it_has(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")
    new = BankLine("B-2", date(2026, 11, 20), Decimal("1.00"), "USD", "m", "c")
    december = BankLine("B-3", date(2026, 12, 2), Decimal("2.00"), "USD", "m", "c")

    with pytest.raises(PeriodClosedError, match=r"1 new line\(s\) are dated in 2026-11 \(reconciled\)"):
        await ledger.import_ledger(tenant, VENDORS, [INV], [LINE, new, december], [])
    harmless = await ledger.import_ledger(tenant, VENDORS, [INV], [LINE, december], [])  # a line already there, and a month that is open

    assert [ln.id for ln in await ledger.bank_lines(tenant, date(2026, 12, 31))] == ["B-1", "B-3"], "B-2 was refused, and so was nothing else of that failed import"
    assert (harmless.lines_added, harmless.lines_unchanged) == (1, 1)


async def test_replace_is_refused_while_a_month_is_signed_off(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")

    with pytest.raises(PeriodClosedError, match="2026-11 are signed off"):
        await ledger.replace_ledger(tenant, VENDORS, [], [], [])

    assert await ledger.invoices(tenant) == [INV]


async def test_a_signed_off_month_belongs_to_one_tenant(ledger):
    mine, other = _tenant(), _tenant()
    await ledger.set_period_state(other, "2026-11", "reconciled", "maya")

    await ledger.import_ledger(mine, VENDORS, [], [LINE], [])

    assert await ledger.period_states(mine) == {}


async def test_a_write_waits_for_the_tenants_lock_and_another_tenant_does_not(ledger, appdata_url, monkeypatch):
    tenant, other = _tenant(), _tenant()

    @asynccontextmanager
    async def impatient():  # a writer that gives up after 300 ms of waiting, so a held lock shows as an error instead of a hang
        async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
            await conn.execute("SET lock_timeout = 300")
            yield conn

    monkeypatch.setattr(store, "get_connection", impatient)
    async with await psycopg.AsyncConnection.connect(appdata_url) as holder:
        await holder.execute("SELECT pg_advisory_xact_lock(hashtext('fin-ledger'), hashtext(%s))", [tenant])

        with pytest.raises(pg_errors.LockNotAvailable):
            await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")
        await ledger.set_period_state(other, "2026-11", "reconciled", "maya")

    await ledger.set_period_state(tenant, "2026-11", "reconciled", "maya")  # the holder committed: the lock is gone
    assert await ledger.period_states(tenant) == {"2026-11": "reconciled"}


async def _hold(ledger, tenant: str, invoice_id: str, who: str = "agent", evidence: str | None = None) -> tuple[int, bool]:
    return await ledger.record_action(
        tenant, who, "hold_payment", invoice_id, None, "bank_details_changed", Decimal("100.00"), "USD", f"hold_payment:{invoice_id}:-", f"call-{uuid.uuid4().hex}", evidence
    )


async def test_a_released_hold_leaves_the_open_list_keeps_who_and_why_and_gives_up_its_key(ledger, appdata_url):
    tenant = _tenant()
    first, _ = await _hold(ledger, tenant, "ERP-1", evidence="mail:VB-1")

    assert await ledger.release_holds(tenant, "ERP-1", "approver", "the vendor confirmed by phone") == [first]
    assert await ledger.release_holds(tenant, "ERP-1", "approver", "again") == [], "only an open hold changes, and it changes once"
    assert await ledger.open_actions(tenant, "hold_payment") == []

    again, created = await _hold(ledger, tenant, "ERP-1")  # the unique key was freed, so a vendor that changes its details twice can be held twice
    assert created and again != first
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        row = await (await conn.execute("SELECT status, released_by, release_reason, idempotency_key, evidence FROM fin_pending_actions WHERE id = %s", [first])).fetchone()
    assert row == ("released", "approver", "the vendor confirmed by phone", f"hold_payment:ERP-1:-#released-{first}", "mail:VB-1")


async def test_a_release_touches_only_its_own_tenants_open_holds_and_never_a_row_of_the_retired_kind(ledger):
    mine, other = _tenant(), _tenant()
    await _hold(ledger, mine, "ERP-1")
    await _hold(ledger, other, "ERP-1")
    # the kind was retired; a row of it may still be on an old volume
    match, _ = await ledger.record_action(mine, "agent", "post_match", "ERP-1", "B-1", "matched", Decimal("100.00"), "USD", "post_match:ERP-1:B-1", f"call-{uuid.uuid4().hex}")

    assert len(await ledger.release_holds(mine, "ERP-1", "approver", "ok")) == 1

    assert len(await ledger.open_actions(other, "hold_payment")) == 1
    assert [a.id for a in await ledger.open_actions(mine)] == [match]


async def test_the_daily_count_is_per_person_and_a_released_hold_still_counts(ledger):
    tenant = _tenant()
    await _hold(ledger, tenant, "ERP-1")
    await _hold(ledger, tenant, "ERP-2")
    await _hold(ledger, tenant, "ERP-3", who="someone-else")
    await ledger.release_holds(tenant, "ERP-1", "approver", "ok")
    day_ago = datetime.now(UTC) - timedelta(hours=24)

    assert await ledger.holds_proposed_since(tenant, "agent", day_ago) == 2
    assert await ledger.holds_proposed_since(tenant, "someone-else", day_ago) == 1
    assert await ledger.holds_proposed_since(tenant, "agent", datetime.now(UTC) + timedelta(minutes=1)) == 0


async def test_the_span_of_a_tenants_lines_is_its_first_and_last_day_and_empty_is_none(ledger):
    tenant = _tenant()
    assert await ledger.bank_line_span(tenant) is None

    await ledger.import_ledger(tenant, VENDORS, [], [LINE, BankLine("B-2", date(2026, 11, 20), Decimal("5.00"), "USD", "x", "x")], [])

    assert await ledger.bank_line_span(tenant) == (date(2026, 11, 2), date(2026, 11, 20))
    assert await ledger.bank_line_span(_tenant()) is None


async def test_vendor_accounts_are_per_tenant_new_ones_are_counted_and_last_paid_only_moves_forward(ledger):
    mine, other = _tenant(), _tenant()

    assert await ledger.import_accounts(mine, [("acme", "DE89370400440532013000", date(2026, 10, 15)), ("acme", "GB82WEST12345698765432", None)]) == 2
    assert await ledger.import_accounts(mine, [("acme", "DE89370400440532013000", date(2026, 3, 1)), ("acme", "GB82WEST12345698765432", date(2026, 11, 1))]) == 0

    assert await ledger.known_accounts(mine) == {
        "acme": [KnownAccount("DE89370400440532013000", date(2026, 10, 15), None), KnownAccount("GB82WEST12345698765432", date(2026, 11, 1), None)]
    }, "an older day changed nothing, and a day arrived for an account that had none"
    assert await ledger.known_accounts(other) == {}


async def test_verifying_an_account_adds_it_once_and_keeps_what_was_paid_on_it(ledger, appdata_url):
    tenant = _tenant()
    await ledger.import_accounts(tenant, [("acme", "DE89370400440532013000", date(2026, 10, 15))])

    assert await ledger.verify_account(tenant, "acme", "GB82WEST12345698765432", "controller", date(2026, 11, 28)) is True
    assert await ledger.verify_account(tenant, "acme", "DE89370400440532013000", "controller", date(2026, 11, 29)) is False, "an account already there is updated, not added"

    known = {k.account: k for k in (await ledger.known_accounts(tenant))["acme"]}
    assert known["DE89370400440532013000"] == KnownAccount("DE89370400440532013000", date(2026, 10, 15), date(2026, 11, 29))
    assert known["GB82WEST12345698765432"] == KnownAccount("GB82WEST12345698765432", None, date(2026, 11, 28))
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        row = await (await conn.execute("SELECT verified_by FROM fin_vendor_accounts WHERE tenant = %s AND account = %s", [tenant, "GB82WEST12345698765432"])).fetchone()
    assert row == ("controller",)


async def test_a_payment_batch_is_kept_once_under_its_digest_read_back_whole_and_seen_by_its_tenant_only(ledger):
    mine, other = _tenant(), _tenant()
    lines = (BatchLine(1, "Acme Corp", "DE89 3704", Decimal("900.00"), "USD", "INV-0110", ""), BatchLine(2, "Globex", "GB82", Decimal("5"), "JPY", "", "INV-1"))
    batch = StoredBatch("3f2a9c1b04de", "maya", None, lines, (("row 3", "amount is missing"),))

    assert await ledger.record_batch(mine, batch) is True
    assert await ledger.record_batch(mine, batch) is False, "the same file is the same row"

    read = await ledger.batch(mine, "3f2a9c1b04de")
    assert read is not None and (read.lines, read.unread, read.submitted_by) == (lines, (("row 3", "amount is missing"),), "maya") and read.submitted_at is not None
    assert await ledger.batch(other, "3f2a9c1b04de") is None

