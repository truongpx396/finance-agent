"""The finance writes: `post_match` and `hold_payment` record what the rules support and nothing else, once, for one tenant. The model names two ids; whether the pair is a match,
whether an invoice is a copy, and the amount are re-derived here from the same rules the reads use."""
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.reconciliation import Invoice, InvoiceKind
from app.core.tool_runtime import NO_CTX_REFUSAL
from app.domains.finance import usecases
from app.domains.finance.action_tools import (
    ACTION_TOOL_CAPABILITIES,
    ACTION_TOOLS,
    _hold_payment_impl,
    _list_pending_impl,
    _post_match_impl,
    hold_payment,
    list_pending_actions,
    post_match,
)
from app.domains.finance.domain import FINANCE_DOMAIN_PLUGIN, FINANCE_MANIFEST
from tests.domains.finance.conftest import CONFIG

CTX = {"tenant": "ecorp", "principal": "controller", "claims": {}}


def test_the_three_writes_are_mutating_and_not_auto_approvable():
    assert ACTION_TOOL_CAPABILITIES == {"post_match": "mutating", "hold_payment": "mutating", "release_hold": "mutating", "list_pending_actions": "read_only"}
    assert {t.name for t in ACTION_TOOLS} == set(ACTION_TOOL_CAPABILITIES)
    assert {"post_match", "hold_payment", "release_hold"} <= set(FINANCE_MANIFEST.allowed_tools)
    assert FINANCE_DOMAIN_PLUGIN.tool_capabilities()["release_hold"] == "mutating"
    assert FINANCE_DOMAIN_PLUGIN.tool_capabilities()["hold_payment"] == "mutating"
    assert not FINANCE_MANIFEST.auto_approvable, "a hold is read back by the payment run, a posted match by the books: neither is a note nobody acts on"


# --- post_match -----------------------------------------------------------------------------------------------------------


async def test_a_match_the_rules_made_is_recorded_with_the_invoices_own_amount(ledger, actions):
    out = await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")

    assert out.status == "recorded"
    [(_, row, key, call)] = actions.rows
    assert (row.kind, row.invoice_id, row.bank_line_id, row.reason, row.proposed_by) == ("post_match", "ERP-20", "A0018", "matched", "controller")
    assert row.amount == next(i.amount for i in (await ledger.invoices("ecorp")) if i.id == "ERP-20") and key == "post_match:ERP-20:A0018" and call == "call-1"


async def test_a_fee_netted_match_can_be_posted_at_the_invoices_amount(ledger, actions):
    out = await usecases.post_match("ecorp", "controller", "ERP-102", "A0082", "call-1")

    assert out.status == "recorded" and actions.rows[0][1].reason == "fee_netted"
    assert actions.rows[0][1].amount == next(i.amount for i in (await ledger.invoices("ecorp")) if i.id == "ERP-102")


@pytest.mark.parametrize(
    ("invoice_id", "line_id", "says"),
    [
        ("ERP-104", "A0084", "partial"),  # the first of two part-payments
        ("ERP-105", "B0087", "duplicate"),  # a second payment of a settled invoice
        ("ERP-20", "A0082", "did not pair"),  # a real line and a real invoice the rules never joined
        ("ERP-999", "A0018", "no invoice ERP-999"),
        ("ERP-20", "NOPE", "no bank line NOPE"),
    ],
)
async def test_a_pair_the_rules_did_not_match_is_refused_and_nothing_is_written(ledger, actions, invoice_id, line_id, says):
    out = await usecases.post_match("ecorp", "controller", invoice_id, line_id, "call-1")

    assert out.status == "refused" and says in out.why
    assert actions.rows == []


async def test_proposing_the_same_match_again_under_a_new_call_id_records_nothing_new(ledger, actions):
    first = await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")
    again = await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-2")  # a replayed turn mints a new tool_call_id

    assert (first.status, again.status) == ("recorded", "already_recorded")
    assert again.action_id == first.action_id and len(actions.rows) == 1


async def test_a_match_is_found_only_in_the_callers_own_ledger(ledger, actions):
    out = await usecases.post_match("someone-else", "p", "ERP-20", "A0018", "call-1")

    assert out.status == "refused" and actions.rows == []


# --- hold_payment ---------------------------------------------------------------------------------------------------------


async def test_a_later_copy_of_an_invoice_can_be_held_as_a_likely_duplicate_for_what_is_still_owed(ledger, actions):
    out = await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")

    assert out.status == "recorded"
    [(_, row, key, _)] = actions.rows
    assert (row.kind, row.invoice_id, row.bank_line_id, row.reason, row.amount) == ("hold_payment", "ERP-115", None, "likely_duplicate", Decimal("1180.00"))
    assert key == "hold_payment:ERP-115:-"


async def test_the_original_of_a_duplicate_group_is_never_held_as_a_duplicate(ledger, actions):
    out = await usecases.hold_payment("ecorp", "controller", "ERP-114", "likely_duplicate", "call-1")

    assert out.status == "refused" and "original" in out.why and "ERP-115" in out.why
    assert actions.rows == []


async def test_an_invoice_the_rules_do_not_see_as_a_copy_is_refused_for_that_reason(ledger, actions):
    out = await usecases.hold_payment("ecorp", "controller", "ERP-9", "likely_duplicate", "call-1")

    assert out.status == "refused" and "copy" in out.why and actions.rows == []


async def test_a_changed_bank_detail_holds_any_unsettled_invoice_and_a_settled_one_has_nothing_to_block(ledger, actions, mailbox):
    held = await usecases.hold_payment("ecorp", "controller", "ERP-9", "bank_details_changed", "call-1", "VB-1")
    settled = await usecases.hold_payment("ecorp", "controller", "ERP-20", "bank_details_changed", "call-2", "VB-1")

    assert held.status == "recorded" and settled.status == "refused" and "already settled" in settled.why
    assert [row.invoice_id for _, row, _, _ in actions.rows] == ["ERP-9"]


async def test_a_second_hold_on_the_same_invoice_for_another_reason_is_the_same_hold(ledger, actions, mailbox):
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")
    again = await usecases.hold_payment("ecorp", "controller", "ERP-115", "bank_details_changed", "call-2", "VB-1")

    assert again.status == "already_recorded" and len(actions.rows) == 1


async def test_a_reason_outside_the_list_is_refused_before_the_ledger_is_read(actions):
    out = await usecases.hold_payment("ecorp", "controller", "ERP-9", "because", "call-1")  # no ledger fixture: it must not get that far

    assert out.status == "refused" and "likely_duplicate" in out.why


# --- the tools ------------------------------------------------------------------------------------------------------------


async def test_the_impls_take_the_tenant_and_principal_from_the_context_and_say_nothing_was_paid(ledger, actions):
    said = await _post_match_impl("ERP-20", "A0018", CTX, "call-1")
    held = await _hold_payment_impl("ERP-115", "likely_duplicate", None, CTX, "call-2")

    assert said.startswith("Recorded pending action #1") and "nothing was paid, posted or sent" in said
    assert held.startswith("Recorded pending action #2") and "1,180.00" in held
    assert {owner for owner, _, _, _ in actions.rows} == {"ecorp"}


async def test_a_refusal_is_returned_as_text_the_model_can_relay(ledger, actions):
    said = await _post_match_impl("ERP-104", "A0084", CTX, "call-1")

    assert said.startswith("Not recorded:") and "partial" in said


async def test_a_replayed_call_says_it_was_already_recorded(ledger, actions):
    await _hold_payment_impl("ERP-115", "likely_duplicate", None, CTX, "call-1")
    again = await _hold_payment_impl("ERP-115", "likely_duplicate", None, CTX, "call-1")

    assert again == "Already recorded as pending action #1; nothing new was recorded."


async def test_the_list_shows_the_open_actions_of_the_callers_tenant_with_their_source(ledger, actions):
    await _hold_payment_impl("ERP-115", "likely_duplicate", None, CTX, "call-1")
    await _post_match_impl("ERP-20", "A0018", CTX, "call-2")
    await usecases.post_match("someone-else", "p", "ERP-20", "A0018", "call-3")  # refused: no such ledger there

    everything = await _list_pending_impl(None, CTX)
    holds = await _list_pending_impl("hold_payment", CTX)

    assert "2 open pending action(s)" in everything and "post_match: invoice ERP-20, bank line A0018" in everything
    assert "1 open pending action(s)" in holds and "post_match" not in holds
    assert "Source: fin_pending_actions (2 open rows)." in everything
    assert (await _list_pending_impl(None, {**CTX, "tenant": "empty"})).startswith("No open pending actions.")


async def test_the_read_tool_answers_through_the_registry_and_every_tool_refuses_without_a_context(ledger, actions):
    assert "No open pending actions" in await list_pending_actions.ainvoke({"kind": None}, config=CONFIG)
    assert await list_pending_actions.ainvoke({"kind": None}, config={"configurable": {}}) == NO_CTX_REFUSAL
    for tool, args in [(post_match, {"invoice_id": "ERP-20", "bank_line_id": "A0018"}), (hold_payment, {"invoice_id": "ERP-115", "reason": "likely_duplicate"})]:
        refused = await tool.ainvoke({"name": tool.name, "args": args, "id": "call-1", "type": "tool_call"}, config={"configurable": {}})
        assert NO_CTX_REFUSAL in str(refused.content)
    assert actions.rows == []


@pytest.mark.parametrize("bad", [{"invoice_id": "  ", "bank_line_id": "A0018"}, {"invoice_id": "ERP-20", "bank_line_id": "x" * 65}])
async def test_a_blank_or_oversized_id_is_rejected_by_the_schema(bad):
    with pytest.raises(ValidationError):
        await post_match.ainvoke({"name": "post_match", "args": bad, "id": "call-1", "type": "tool_call"}, config=CONFIG)


async def test_a_credit_note_cannot_be_held_because_nothing_is_paid_on_it(ledger, actions, mailbox):
    credit = Invoice("CN-1", "acme", "CN-0001", Decimal("300.00"), "USD", InvoiceKind.CREDIT_NOTE)
    await ledger.import_ledger("ecorp", {}, [credit], [], [])

    out = await usecases.hold_payment("ecorp", "controller", "CN-1", "bank_details_changed", "call-1", "VB-1")

    assert out.status == "refused" and "credit note" in out.why
    assert actions.rows == []
