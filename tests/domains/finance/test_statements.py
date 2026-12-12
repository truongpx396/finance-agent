"""Statements and signed-off months through the use cases, over the in-memory fake. The SQL (the lock, the guard in the same transaction, the append-only events) is
`tests/integration/test_finance_ledger_real_postgres.py`."""
from datetime import date
from decimal import Decimal

import pytest

from app.core.reconciliation import BankLine, Direction
from app.core.statements import PeriodState, Statement
from app.domains.finance import usecases
from app.domains.finance.ports import (
    PeriodClosedError,
    PeriodStateError,
    StatementRefusedError,
)
from app.domains.finance.tools import reconciliation_summary
from tests.domains.finance.conftest import CONFIG

NOV = Statement("main", "USD", date(2026, 11, 1), date(2026, 11, 30), Decimal("1000.00"), Decimal("850.00"))
LINES = [BankLine("S-1", date(2026, 11, 3), Decimal("100.00"), "USD", "INV-0001", "ACME CORP"), BankLine("S-2", date(2026, 11, 9), Decimal("50.00"), "USD", "INV-0002", "ACME CORP")]


async def test_a_statement_that_adds_up_is_stored_with_its_balances_as_the_proof(ledger):
    result = await usecases.import_statement("ecorp", NOV, LINES)

    assert result.lines_added == 2
    assert await ledger.statements("ecorp") == [NOV]


async def test_a_statement_that_does_not_add_up_is_refused_whole_and_nothing_is_stored(ledger):
    wrong = Statement("main", "USD", NOV.start, NOV.end, Decimal("1000.00"), Decimal("900.00"))

    with pytest.raises(StatementRefusedError, match=r"50\.00 more than the lines explain"):
        await usecases.import_statement("ecorp", wrong, LINES)

    assert await ledger.statements("ecorp") == []
    assert not any(ln.id.startswith("S-") for ln in ledger.tenants["ecorp"].lines)


async def test_a_statement_with_a_row_that_could_not_be_read_is_refused_because_it_cannot_be_checked(ledger):
    with pytest.raises(StatementRefusedError, match="1 row"):
        await usecases.import_statement("ecorp", NOV, LINES, unreadable=[("S-3", "bank_a", "amount is missing")])

    assert await ledger.statements("ecorp") == []


async def test_the_same_statement_again_adds_nothing_and_a_restated_one_is_refused(ledger):
    await usecases.import_statement("ecorp", NOV, LINES)

    again = await usecases.import_statement("ecorp", NOV, LINES)
    restated = Statement("main", "USD", NOV.start, NOV.end, Decimal("1000.00"), Decimal("849.00"))
    with pytest.raises(StatementRefusedError, match="does not restate"):
        await usecases.import_statement("ecorp", restated, [LINES[0], BankLine("S-2", date(2026, 11, 9), Decimal("51.00"), "USD", "INV-0002", "ACME CORP")])

    assert (again.lines_added, again.lines_unchanged) == (0, 2)
    assert await ledger.statements("ecorp") == [NOV]


async def test_money_in_counts_for_the_balance_and_a_second_account_is_its_own_statement(ledger):
    refund = BankLine("S-9", date(2026, 11, 4), Decimal("20.00"), "USD", "REFUND", "ACME CORP", Direction.IN)
    await usecases.import_statement("ecorp", Statement("main", "USD", NOV.start, NOV.end, Decimal("100.00"), Decimal("120.00")), [refund])
    other = BankLine("ops-usd/1", date(2026, 11, 5), Decimal("5.00"), "USD", "m", "c", Direction.OUT, "ops-usd")

    await usecases.import_statement("ecorp", Statement("ops-usd", "USD", NOV.start, NOV.end, Decimal("5.00"), Decimal("0.00")), [other])

    assert [(s.account, s.closing) for s in await ledger.statements("ecorp")] == [("main", Decimal("120.00")), ("ops-usd", Decimal("0.00"))]


async def test_a_signed_off_month_takes_no_new_line_but_takes_the_same_statement_again(ledger):
    await usecases.import_statement("ecorp", NOV, LINES)
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")

    with pytest.raises(PeriodClosedError, match=r"2026-11 \(reconciled\)"):
        await usecases.import_ledger("ecorp", {}, [], [BankLine("S-3", date(2026, 11, 20), Decimal("1.00"), "USD", "m", "c")], [])
    harmless = await usecases.import_statement("ecorp", NOV, LINES)

    assert harmless.lines_added == 0
    assert "S-3" not in {ln.id for ln in ledger.tenants["ecorp"].lines}


async def test_reopening_a_month_lets_a_line_in_again_and_a_locked_month_cannot_be_reopened(ledger):
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.OPEN, "maya")
    await usecases.import_ledger("ecorp", {}, [], [BankLine("S-3", date(2026, 11, 20), Decimal("1.00"), "USD", "m", "c")], [])

    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.LOCKED, "sam")
    with pytest.raises(PeriodStateError, match="final"):
        await usecases.set_period_state("ecorp", "2026-11", PeriodState.OPEN, "maya")

    assert [(m, a, b, who) for m, a, b, who in ledger.tenants["ecorp"].events] == [
        ("2026-11", "open", "reconciled", "maya"),
        ("2026-11", "reconciled", "open", "maya"),
        ("2026-11", "open", "reconciled", "maya"),
        ("2026-11", "reconciled", "locked", "sam"),
    ]


async def test_signing_a_month_off_twice_records_it_once(ledger):
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")

    assert len(ledger.tenants["ecorp"].events) == 1


@pytest.mark.parametrize(("period", "by"), [("2026-13", "maya"), ("Nov 2026", "maya"), ("2026-11-01", "maya"), ("2026-11", "  ")])
async def test_a_month_that_is_not_a_month_or_a_sign_off_with_no_name_is_refused(ledger, period, by):
    with pytest.raises(PeriodStateError):
        await usecases.set_period_state("ecorp", period, PeriodState.RECONCILED, by)

    assert ledger.tenants["ecorp"].periods == {}


async def test_a_match_cannot_be_posted_to_a_line_of_a_signed_off_month_and_can_once_it_is_reopened(ledger, actions):
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")

    refused = await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.OPEN, "maya")
    allowed = await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-2")

    assert refused.status == "refused" and "2026-11, which is reconciled" in refused.why
    assert allowed.status == "recorded" and len(actions.rows) == 1


async def test_replacing_a_ledger_with_a_signed_off_month_is_refused(ledger):
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")

    with pytest.raises(PeriodClosedError, match="2026-11 are signed off"):
        await usecases.load_ledger("ecorp", {}, [], [], [])

    assert ledger.tenants["ecorp"].lines, "the ledger was not touched"


async def test_another_tenants_month_is_not_signed_off_by_this_ones(ledger):
    await usecases.set_period_state("other", "2026-11", PeriodState.RECONCILED, "maya")

    await usecases.import_ledger("ecorp", {}, [], [BankLine("S-3", date(2026, 11, 20), Decimal("1.00"), "USD", "m", "c")], [])


async def test_the_summary_says_which_months_of_the_range_are_signed_off(ledger):
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "maya")

    out = await reconciliation_summary.ainvoke({"start": "2026-10-15", "end": "2026-11-30"}, config=CONFIG)

    assert "Month state (open, or signed off as reconciled or locked): 2026-10 open, 2026-11 reconciled." in out
