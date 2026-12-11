"""Closing the loop on actions: a hold can be lifted, the payment run can read the open holds, the recorded matches leave as a journal, and the model no longer chooses the period or
the reason for a bank-details hold. Over the in-memory fakes; the SQL is `tests/integration/test_finance_ledger_real_postgres.py` and `test_store_actions.py` (statement shape)."""
import dataclasses
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.core.reconciliation import BankLine
from app.core.statements import PeriodState
from app.core.tool_runtime import NO_CTX_REFUSAL
from app.domains.finance import usecases
from app.domains.finance.action_tools import (
    _hold_payment_impl,
    _list_pending_impl,
    _release_hold_impl,
    hold_payment,
    release_hold,
)
from app.domains.finance.ports import PeriodUnresolvedError
from app.domains.finance.tools import (
    find_duplicate_payments,
    list_exceptions,
    reconciliation_summary,
)
from tests.domains.finance.conftest import CONFIG

CTX = {"tenant": "ecorp", "principal": "controller", "claims": {}}


# --- the period is resolved in code ---------------------------------------------------------------------------------------


async def test_a_period_the_request_names_is_used_as_given_when_the_ledger_has_lines_in_it(ledger):
    period = await usecases.resolve_period("ecorp", date(2026, 11, 5), date(2026, 11, 15))

    assert (period.start, period.end) == (date(2026, 11, 5), date(2026, 11, 15))
    assert period.line().startswith("Period: 2026-11-05 to 2026-11-15 (the days given in the request")


async def test_no_period_named_is_the_oldest_month_with_lines_that_nobody_signed_off(ledger):
    await usecases.import_ledger("ecorp", {}, [], [BankLine("O-1", date(2026, 10, 14), Decimal("5.00"), "USD", "x", "x")], [])

    october = await usecases.resolve_period("ecorp", None, None)
    await usecases.set_period_state("ecorp", "2026-10", PeriodState.RECONCILED, "controller")
    november = await usecases.resolve_period("ecorp", None, None)

    assert (october.start, october.end) == (date(2026, 10, 1), date(2026, 10, 31)) and "2026-10" in october.how
    assert (november.start, november.end) == (date(2026, 11, 1), date(2026, 11, 30))


async def test_when_every_month_is_signed_off_there_is_no_open_period_and_the_person_is_asked(ledger):
    await usecases.set_period_state("ecorp", "2026-11", PeriodState.RECONCILED, "controller")

    with pytest.raises(PeriodUnresolvedError, match=r"signed off.*name the month"):
        await usecases.resolve_period("ecorp", None, None)


@pytest.mark.parametrize(("start", "end"), [(date(2026, 12, 1), date(2026, 12, 31)), (date(2025, 1, 1), date(2025, 12, 31)), (date(2026, 11, 1), date(2026, 11, 10))])
async def test_a_period_outside_every_line_is_refused_with_what_the_ledger_does_hold(ledger, start, end):
    """The failure it closes: a model that guessed the wrong year was answered with zeroes and nobody saw."""
    with pytest.raises(PeriodUnresolvedError, match=r"holds bank lines from 2026-11-11 to 2026-11-30; nothing is dated between"):
        await usecases.resolve_period("ecorp", start, end)


async def test_one_day_without_the_other_is_refused_in_words(ledger):
    with pytest.raises(PeriodUnresolvedError, match="both the first and the last day of the period, or neither"):
        await usecases.resolve_period("ecorp", date(2026, 11, 1), None)


async def test_an_empty_ledger_has_no_period(actions):
    from app.domains.finance.ports import ledger_store
    from tests.fakes.ledger import InMemoryLedgerStore

    with ledger_store.overriding(InMemoryLedgerStore()), pytest.raises(PeriodUnresolvedError, match="no bank lines"):
        await usecases.resolve_period("ecorp", None, None)


async def test_the_three_period_tools_answer_with_no_days_and_say_which_period_they_used(ledger):
    for tool in (reconciliation_summary, list_exceptions, find_duplicate_payments):
        out = await tool.ainvoke({}, config=CONFIG)  # a model that leaves both out, as a local one does

        assert out.startswith("Period: 2026-11-01 to 2026-11-30 (the tenant's open close period, 2026-11"), tool.name


async def test_written_nulls_mean_no_period_and_one_sided_or_wrong_year_periods_are_refused_not_answered(ledger):
    same = await reconciliation_summary.ainvoke({"start": "null", "end": ""}, config=CONFIG)
    half = await reconciliation_summary.ainvoke({"start": "2026-11-01", "end": None}, config=CONFIG)
    wrong_year = await list_exceptions.ainvoke({"start": "2025-11-01", "end": "2025-11-30", "kind": None}, config=CONFIG)

    assert same.startswith("Period: 2026-11-01 to 2026-11-30")
    assert half.startswith("Give both the first and the last day")
    assert "nothing is dated between 2025-11-01 and 2025-11-30" in wrong_year and "Source:" not in wrong_year


# --- the reason for a bank-details hold is the vendor's email, not the model's reading ------------------------------------


async def test_a_bank_details_hold_names_the_vendors_email_and_keeps_it_as_evidence(ledger, actions, mailbox):
    out = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", " VB-1 ")

    assert out.status == "recorded"
    assert actions.rows[0][1].evidence == "mail:VB-1"
    assert "(mail:VB-1)" in await _list_pending_impl("hold_payment", CTX)


@pytest.mark.parametrize(
    ("mail_id", "says"),
    [
        (None, "needs the vendor's email"),
        ("", "needs the vendor's email"),
        ("the vendor wrote to us", "needs the vendor's email"),  # a sentence is not a reference
        ("NOPE-9", "no mail item NOPE-9"),
        ("CO-1", "filed as complaint, not vendor billing"),
    ],
)
async def test_a_bank_details_hold_without_a_real_vendor_billing_email_is_refused(ledger, actions, mailbox, mail_id, says):
    out = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", mail_id)

    assert out.status == "refused" and says in out.why
    assert actions.rows == []


async def test_another_tenants_email_does_not_back_a_hold(ledger, actions, mailbox):
    mailbox.seed("someone-else", "VB-OTHER", category="vendor_billing")

    out = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-OTHER")

    assert out.status == "refused" and "no mail item VB-OTHER" in out.why


async def test_a_duplicate_hold_needs_no_email_and_the_tool_passes_the_reference_through(ledger, actions, mailbox):
    plain = await _hold_payment_impl("ERP-115", "likely_duplicate", None, CTX, "call-1")
    with_mail = await _hold_payment_impl("ERP-9", "bank_details_changed", "VB-1", CTX, "call-2")
    without = await _hold_payment_impl("ERP-106", "bank_details_changed", None, CTX, "call-3")

    assert plain.startswith("Recorded pending action #1") and with_mail.startswith("Recorded pending action #2")
    assert without.startswith("Not recorded:") and "mail_id" in without


async def test_the_hold_tool_accepts_a_call_that_leaves_mail_id_out(ledger, actions, mailbox):
    out = await hold_payment.ainvoke({"name": "hold_payment", "args": {"invoice_id": "ERP-115", "reason": "likely_duplicate"}, "id": "call-1", "type": "tool_call"}, config=CONFIG)

    assert "Recorded pending action #1" in str(out.content)


# --- a cap on how many holds one person proposes in a day -----------------------------------------------------------------


async def test_a_person_who_proposes_more_holds_than_the_cap_in_a_day_is_refused_until_a_person_looks(ledger, actions, mailbox, monkeypatch):
    monkeypatch.setattr(settings, "finance_max_holds_per_day", 2)
    first = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-1")
    second = await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-2")
    third = await usecases.hold_payment("ecorp", "controller", "ERP-106", "bank_details_changed", "call-3", "VB-1")
    replay = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-4", "VB-1")
    other = await usecases.hold_payment("ecorp", "someone-else", "ERP-106", "bank_details_changed", "call-5", "VB-1")

    assert (first.status, second.status) == ("recorded", "recorded")
    assert third.status == "refused" and "limit is 2" in third.why and "FINANCE_MAX_HOLDS_PER_DAY" in third.why
    assert replay.status == "already_recorded", "a hold already open is not a new one, so the cap never refuses a replay"
    assert other.status == "recorded", "the cap is per person"


async def test_a_released_hold_still_counts_toward_the_cap(ledger, actions, mailbox, monkeypatch):
    monkeypatch.setattr(settings, "finance_max_holds_per_day", 1)
    await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-1")
    await usecases.release_hold("ecorp", "controller", "ERP-9", "the vendor confirmed it")

    again = await usecases.hold_payment("ecorp", "controller", "ERP-106", "bank_details_changed", "call-2", "VB-1")

    assert again.status == "refused", "otherwise hold, release, hold, release would get round it"


# --- release_hold ---------------------------------------------------------------------------------------------------------


async def test_a_release_frees_the_invoice_keeps_who_and_why_and_lets_it_be_held_again(ledger, actions, mailbox):
    await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-1")

    out = await usecases.release_hold("ecorp", "approver", "ERP-9", "  the controller   phoned the vendor\n and confirmed ")

    assert out.status == "released" and out.action_ids == (1,) and out.amount is not None and out.invoice_id == "ERP-9"
    assert actions.released == {1: ("approver", "the controller phoned the vendor and confirmed")}, "the sentence is kept on one line"
    assert await usecases.held_invoice_ids("ecorp") == frozenset()
    again = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-2", "VB-1")
    assert again.status == "recorded" and again.action_id == 2, "a vendor can change its details twice: the released hold gave up its key"


@pytest.mark.parametrize(("why", "says"), [("", "says why"), ("   ", "says why"), ("x" * 301, "301 characters")])
async def test_a_release_without_a_reason_or_with_an_essay_is_refused_and_the_hold_stands(ledger, actions, mailbox, why, says):
    await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-1")

    out = await usecases.release_hold("ecorp", "approver", "ERP-9", why)

    assert out.status == "refused" and says in out.why
    assert await usecases.held_invoice_ids("ecorp") == {"ERP-9"}


async def test_there_is_nothing_to_release_on_an_invoice_with_no_open_hold_or_in_another_tenant(ledger, actions, mailbox):
    await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-1")

    none = await usecases.release_hold("ecorp", "approver", "ERP-115", "reason")
    other_tenant = await usecases.release_hold("someone-else", "approver", "ERP-9", "reason")
    first = await usecases.release_hold("ecorp", "approver", "ERP-9", "reason")
    twice = await usecases.release_hold("ecorp", "approver", "ERP-9", "reason")

    assert none.status == "refused" and "no open hold on invoice ERP-115" in none.why
    assert other_tenant.status == "refused" and first.status == "released" and twice.status == "refused"


async def test_a_post_match_is_not_a_hold_and_cannot_be_released(ledger, actions):
    await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")

    out = await usecases.release_hold("ecorp", "approver", "ERP-20", "reason")

    assert out.status == "refused" and [a.kind for a in await usecases.open_actions("ecorp")] == ["post_match"]


async def test_the_release_tool_says_what_it_allowed_and_what_it_did_not_do(ledger, actions):
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")

    said = await _release_hold_impl("ERP-115", "it is a different invoice", CTX)
    refused = await _release_hold_impl("ERP-115", "again", CTX)

    assert said.startswith("Released the hold on invoice ERP-115 (pending action #1), 1,180.00 USD.") and "may pay it" in said and "Nothing was paid" in said
    assert refused.startswith("Not released:") and "no open hold" in refused


async def test_the_release_tool_refuses_without_a_context_and_without_a_reason():
    out = await release_hold.ainvoke({"name": "release_hold", "args": {"invoice_id": "ERP-115", "why": "ok"}, "id": "c", "type": "tool_call"}, config={"configurable": {}})
    assert NO_CTX_REFUSAL in str(out.content)

    with pytest.raises(ValidationError):
        await release_hold.ainvoke({"name": "release_hold", "args": {"invoice_id": "ERP-115", "why": "  "}, "id": "c", "type": "tool_call"}, config=CONFIG)


# --- what the payment run and the ERP read -------------------------------------------------------------------------------


async def test_the_open_holds_are_a_file_the_payment_run_can_read(ledger, actions, mailbox):
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")
    await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-2", "VB-1")
    await usecases.release_hold("ecorp", "approver", "ERP-115", "different invoice")

    lines = (await usecases.holds_export("ecorp")).splitlines()

    assert lines[0] == "invoice_id,invoice_number,vendor,amount,currency,reason,evidence,proposed_by,action_id,held_since"
    assert len(lines) == 2 and lines[1].startswith("ERP-9,") and ",bank_details_changed,mail:VB-1,controller,2," in lines[1]
    assert await usecases.holds_export("someone-else") == lines[0] + "\n"


async def test_a_recorded_match_leaves_as_a_journal_row_and_exporting_marks_nothing_done(ledger, actions):
    await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")
    await usecases.post_match("ecorp", "controller", "ERP-102", "A0082", "call-2")  # a fee was netted off

    text, withheld = await usecases.journal_export("ecorp")
    again, _ = await usecases.journal_export("ecorp")

    rows = [line.split(",") for line in text.splitlines()]
    assert rows[0][:2] == ["action_id", "invoice_id"] and withheld == []
    by_id = {r[1]: r for r in rows[1:]}
    assert by_id["ERP-20"][0] == "1" and by_id["ERP-20"][4] == "A0018" and by_id["ERP-20"][9] == "0.00" and by_id["ERP-20"][11] == "matched"
    assert by_id["ERP-102"][11] == "fee_netted" and Decimal(by_id["ERP-102"][9]) > 0, "the fee netted off is the difference between the invoice and what the bank paid"
    assert again == text and [a.id for a in await usecases.open_actions("ecorp", "post_match")] == [1, 2], "an export changes nothing; a person says when the ERP took it"


async def test_a_match_the_rules_no_longer_support_is_withheld_with_why_never_exported(ledger, actions):
    await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")
    await usecases.post_match("ecorp", "controller", "ERP-102", "A0082", "call-2")
    changed = dataclasses.replace(next(i for i in await ledger.invoices("ecorp") if i.id == "ERP-20"), amount=Decimal("999.99"))
    await usecases.import_ledger("ecorp", {}, [changed], [], [])  # the ERP now says the invoice is for another amount

    text, withheld = await usecases.journal_export("ecorp")

    assert [r.split(",")[1] for r in text.splitlines()[1:]] == ["ERP-102"]
    assert [(i, why.startswith("the rules now place bank line A0018")) for i, why in withheld] == [(1, True)]


async def test_a_person_telling_the_app_the_erp_took_a_journal_closes_those_matches_once(ledger, actions):
    await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-2")

    done = await usecases.complete_matches("ecorp", [1, 2], " finance ", " QBO-BATCH-7 ")
    again = await usecases.complete_matches("ecorp", [1, 2], "finance", "QBO-BATCH-7")
    foreign = await usecases.complete_matches("someone-else", [1], "finance", "x")

    assert done == [1], "the hold is not a match, and is left open"
    assert again == [] and foreign == []
    assert actions.completed == {1: ("finance", "QBO-BATCH-7")}
    assert [a.id for a in await usecases.open_actions("ecorp")] == [2] and (await usecases.journal_export("ecorp"))[0].count("\n") == 1


@pytest.mark.parametrize(("who", "ref"), [("", "ref"), ("finance", "  "), ("  ", "")])
async def test_completing_a_match_records_who_and_the_erps_reference(ledger, actions, who, ref):
    with pytest.raises(ValueError, match="reference and who"):
        await usecases.complete_matches("ecorp", [1], who, ref)
