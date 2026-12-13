"""The statement traced back to the runs, through the use case and the tool (app/domains/finance/run_trace.py, docs/TOOL_PATTERNS.md 199), over the in-memory stores.

A run is really prepared (the screen, the file, the record), the bank's lines are really imported, and the answer is the tool's: counted by code, with the lines that matter named."""
from datetime import date

from app.domains.finance import usecases
from app.domains.finance.action_tools import (
    _list_pending_impl,  # noqa: F401 - the same ctx shape as the other tools' tests
)
from app.domains.finance.rules.reconciliation import BankLine, Direction
from app.domains.finance.tools import trace_payments
from tests.domains.finance.conftest import CONFIG, run

DAY = date(2026, 12, 15)


async def bank_lines(*lines: BankLine) -> None:
    await usecases.import_ledger("ecorp", {}, [], list(lines), [])


def out(i: str, who: str, amount: str, memo: str, day: date = DAY, currency: str = "USD") -> BankLine:
    from decimal import Decimal

    return BankLine(i, day, Decimal(amount), currency, memo, who, Direction.OUT)


async def test_a_run_the_bank_paid_is_traced_by_the_reference_written_into_its_remittance_text(ready):
    prepared = await run()
    ref = prepared.lines[0].end_to_end_id
    await bank_lines(out("T1", "ACME CORP", "900.00", f"INV-0110 {ref}"))

    got = await usecases.trace_period("ecorp", DAY, DAY)

    assert [(t.bank.id, t.how) for t in got.trace.traced] == [("T1", "reference")] and got.trace.problems == 0 and got.money_out == 1


async def test_a_payment_to_a_vendor_that_no_run_asked_for_is_found_and_named_by_the_tool(ready):
    await run()
    await bank_lines(out("T2", "UMBRELLA LOGISTICS", "927.79", "URGENT PLEASE PAY"))

    said = await trace_payments.ainvoke({"start": "2026-12-15", "end": "2026-12-15"}, config=CONFIG)

    assert "Paid outside any run: 1." in said and "OUTSIDE T2" in said and "927.79 USD" in said and "no run asked for it" in said
    assert "Source: fin_bank_lines" in said and "<retrieved_document>" in said, "a payee's name is the bank's text, so it is framed as data"


async def test_a_run_payment_the_bank_never_showed_is_not_seen_once_the_statement_has_moved_on(ready):
    prepared = await run()
    await bank_lines(out("T3", "SOMEONE ELSE", "10.00", "x", day=date(2026, 12, 22)))

    got = await usecases.trace_period("ecorp", date(2026, 12, 15), date(2026, 12, 22))

    assert [p.line.end_to_end_id for p in got.trace.unseen] == [prepared.lines[0].end_to_end_id] and got.trace.other_out == 1


async def test_a_line_with_no_reference_is_traced_by_amount_and_payee_and_one_tenants_runs_are_not_anothers(ready, runs):
    await run()
    await bank_lines(out("T4", "ACME CORP", "900.00", "payment"))

    mine = await usecases.trace_period("ecorp", DAY, DAY)

    assert [(t.bank.id, t.how) for t in mine.trace.traced] == [("T4", "amount and payee")] and mine.trace.outside == []
    assert await runs.runs_between("other", date(2026, 1, 1), date(2027, 1, 1)) == []
    assert (await usecases.trace_period("ecorp", date(2026, 10, 1), date(2026, 10, 31))).trace.traced == [], "a period before the run traces nothing to it"


async def test_the_tool_refuses_without_a_context_and_takes_the_month_so_far_when_no_days_are_named(ready):
    from app.core.tool_runtime import NO_CTX_REFUSAL

    refused = await trace_payments.ainvoke({"start": None, "end": None}, config={"configurable": {}})
    said = await trace_payments.ainvoke({"start": None, "end": None}, config=CONFIG)

    assert NO_CTX_REFUSAL in str(refused) and said.startswith("Period: ") and "the month so far" in said and "Paid outside any run:" in said
