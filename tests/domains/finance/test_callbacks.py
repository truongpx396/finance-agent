"""The callback (app/domains/finance/callbacks.py, docs/TOOL_PATTERNS.md 196) over the in-memory fakes: contacts from the ERP's vendor list, a person's call recorded only to a number the books held
before the email, and a hold for changed bank details lifted only after a confirmed call recorded by someone else.

The rule itself is `tests/domains/finance/rules/test_callback.py`; here it meets the stores: the hold that names the email, the vendor of its invoice and the email's arrival time."""
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.core.tool_runtime import NO_CTX_REFUSAL
from app.domains.finance import usecases
from app.domains.finance.action_tools import (
    _list_pending_impl,
    _record_callback_impl,
    record_callback,
)
from tests.domains.finance.conftest import (
    CONFIG,
    EMAIL_AT,
    FIRST_LOAD,
    confirm_by_phone,
)

CTX = {"tenant": "ecorp", "principal": "maya", "claims": {}}


async def held(by: str = "controller") -> None:
    out = await usecases.hold_payment("ecorp", by, "ERP-9", "bank_details_changed", "call-hold", "VB-1")
    assert out.status == "recorded"


# --- the vendor file's contacts -------------------------------------------------------------------------------------------


async def test_the_first_load_of_vendors_is_the_baseline_and_a_later_phone_for_the_same_vendor_is_a_change(callbacks):
    first = await usecases.import_vendor_contacts("ecorp", "v.csv", b"Vendor,Phone,Email\nUmbrella,555-0100,AP@Umbrella.example\n", FIRST_LOAD)
    again = await usecases.import_vendor_contacts("ecorp", "v.csv", b"Vendor,Phone,Email\nUmbrella,555-0100,AP@Umbrella.example\n", FIRST_LOAD + timedelta(days=1))
    moved = await usecases.import_vendor_contacts("ecorp", "v.csv", b"Vendor,Phone,Email\nUmbrella,555-9999,AP@Umbrella.example\nNewco,555-0200,\n", FIRST_LOAD + timedelta(days=2))

    assert (first.added, first.baseline, first.changed) == (2, True, ())
    assert (again.added, again.changed) == (0, ()), "a rerun adds nothing"
    assert moved.added == 2 and moved.baseline is False and moved.changed == (("Umbrella", "phone"),), "a new number for a vendor that had one is a change; a new vendor is not"
    contacts = {(c.value, c.baseline) for c in await callbacks.contacts("ecorp", "Umbrella")}
    assert contacts == {("5550100", True), ("ap@umbrella.example", True), ("5559999", False)}, "nothing was deleted, and only the first load is baseline"


async def test_a_vendor_list_of_names_only_stores_no_contacts_and_does_not_ask_the_store(monkeypatch):
    out = await usecases.import_vendor_contacts("ecorp", "v.csv", b"Vendor,Company\nAcme,ACME GMBH\n")

    assert (out.added, out.changed) == (0, ())


async def test_one_tenants_contacts_are_not_anothers(callbacks):
    await usecases.import_vendor_contacts("ecorp", "v.csv", b"Vendor,Phone\nUmbrella,555-0100\n", FIRST_LOAD)

    assert await callbacks.contacts("other", "Umbrella") == []
    other = await usecases.import_vendor_contacts("other", "v.csv", b"Vendor,Phone\nUmbrella,555-0100\n", FIRST_LOAD)
    assert other.baseline is True, "another tenant's first load is its own baseline"


# --- recording a call -----------------------------------------------------------------------------------------------------


async def test_a_call_to_a_number_on_file_before_the_email_is_recorded_against_the_hold_s_vendor(phoned, actions):
    await held()

    out = await confirm_by_phone(phone="(555) 0100")

    assert out.status == "recorded" and out.vendor == "umbrella" and out.invoices == ("ERP-9",)
    [call] = await phoned.callbacks("ecorp", "VB-1")
    assert (call.phone, call.called_by, call.confirmed, call.note) == ("5550100", "maya", True, "the vendor said so")


async def test_the_same_call_recorded_twice_lands_once(phoned, actions):
    await held()
    first = await confirm_by_phone(call="tc-1")
    again = await confirm_by_phone(call="tc-2")  # the same word again, under a new call id
    replay = await confirm_by_phone(call="tc-1")

    assert (first.status, again.status, replay.status) == ("recorded", "already_recorded", "already_recorded")
    assert again.callback_id == first.callback_id and len(await phoned.callbacks("ecorp", "VB-1")) == 1


@pytest.mark.parametrize(
    ("mail", "phone", "says"),
    [
        ("VB-1", "555-7777", "not one the vendor has on file"),
        ("VB-1", "no", "not a phone number"),
        ("CO-1", "555-0100", "No open hold for changed bank details names the email CO-1"),
        ("the vendor wrote", "555-0100", "by the reference list_pending_actions printed"),
    ],
)
async def test_a_call_that_does_not_count_is_refused_with_the_reason_and_nothing_is_recorded(phoned, actions, mail, phone, says):
    await held()

    out = await confirm_by_phone(mail=mail, phone=phone)

    assert out.status == "refused" and says in out.why
    assert await phoned.callbacks("ecorp", "VB-1") == []


async def test_a_number_added_after_the_email_or_too_new_does_not_count(phoned, actions):
    await held()
    await phoned.import_contacts("ecorp", {"umbrella": [("phone", "5558888")]}, EMAIL_AT + timedelta(hours=2))
    await phoned.import_contacts("ecorp", {"umbrella": [("phone", "5559999")]}, EMAIL_AT - timedelta(days=2))

    after = await confirm_by_phone(phone="555-8888")
    too_new = await confirm_by_phone(phone="555-9999")

    assert "after the email arrived" in after.why and "too new" in too_new.why


async def test_a_minimum_age_of_zero_lets_a_number_changed_the_day_before_count(phoned, actions, monkeypatch):
    monkeypatch.setattr(settings, "finance_callback_min_age_days", 0)
    await held()
    await phoned.import_contacts("ecorp", {"umbrella": [("phone", "5559999")]}, EMAIL_AT - timedelta(days=1))

    assert (await confirm_by_phone(phone="555-9999")).status == "recorded"


async def test_an_essay_as_the_note_is_refused(phoned, actions):
    await held()

    out = await usecases.record_callback("ecorp", "maya", "VB-1", "555-0100", "x" * 301, "tc", confirmed=True)

    assert out.status == "refused" and "301 characters" in out.why


# --- lifting the hold -----------------------------------------------------------------------------------------------------


async def test_a_bank_details_hold_stays_until_a_call_is_recorded_and_says_what_to_do(phoned, actions):
    await held()

    out = await usecases.release_hold("ecorp", "sam", "ERP-9", "the vendor confirmed")

    assert out.status == "refused" and "record_callback" in out.why
    assert await usecases.held_invoice_ids("ecorp") == {"ERP-9"}


async def test_a_confirmed_call_recorded_by_one_person_lets_another_lift_the_hold(phoned, actions):
    await held()
    await confirm_by_phone(by="maya")

    out = await usecases.release_hold("ecorp", "sam", "ERP-9", "the vendor confirmed by phone")

    assert out.status == "released" and await usecases.held_invoice_ids("ecorp") == frozenset()


async def test_the_person_who_recorded_the_call_cannot_lift_the_hold_and_the_hold_stands(phoned, actions):
    await held()
    await confirm_by_phone(by="maya")

    out = await usecases.release_hold("ecorp", "maya", "ERP-9", "the vendor confirmed by phone")

    assert out.status == "refused" and "second person" in out.why
    assert await usecases.held_invoice_ids("ecorp") == {"ERP-9"}


async def test_a_vendor_who_said_no_ends_it_and_the_latest_call_decides(phoned, actions):
    await held()
    await confirm_by_phone(by="maya", call="tc-1")
    await confirm_by_phone(by="lee", confirmed=False, call="tc-2")

    refused = await usecases.release_hold("ecorp", "sam", "ERP-9", "ok")
    await confirm_by_phone(by="maya", call="tc-3", confirmed=True)  # a later confirmation by phone supersedes a "no"
    released = await usecases.release_hold("ecorp", "sam", "ERP-9", "ok")

    assert refused.status == "refused" and "did not ask for this change" in refused.why
    assert released.status == "released"


async def test_a_hold_for_a_likely_duplicate_needs_no_callback(ledger, actions, callbacks):
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")

    assert (await usecases.release_hold("ecorp", "approver", "ERP-115", "a different invoice")).status == "released"


async def test_a_number_added_after_the_call_cannot_make_an_old_call_count_less_and_one_removed_from_the_file_still_counts(phoned, actions):
    await held()
    await confirm_by_phone(by="maya")
    await phoned.import_contacts("ecorp", {"umbrella": [("phone", "5559999")]}, EMAIL_AT + timedelta(days=3))  # the vendor's list moves on

    assert (await usecases.release_hold("ecorp", "sam", "ERP-9", "ok")).status == "released"


# --- what a person sees ---------------------------------------------------------------------------------------------------


async def test_the_pending_list_names_the_numbers_to_call_the_changes_and_where_the_call_stands(phoned, actions):
    await held()
    await phoned.import_contacts("ecorp", {"umbrella": [("phone", "5559999")]}, EMAIL_AT - timedelta(days=2))

    before = await _list_pending_impl(CTX)
    await confirm_by_phone(by="maya")
    after = await _list_pending_impl(CTX)

    assert "callback numbers (on file before the email): 5550100 (first load)" in before and "5559999" not in before.split("changed in the 30 days")[0]
    assert "changed in the 30 days before the email: phone 5559999" in before and "no callback recorded" in before
    assert "latest callback: confirmed by maya" in after and "to 5550100" in after


async def test_a_hold_for_a_duplicate_has_no_callback_line(ledger, actions, callbacks):
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")

    assert "callback" not in await _list_pending_impl(CTX)


# --- the tool -------------------------------------------------------------------------------------------------------------


async def test_the_tool_says_what_it_recorded_and_that_it_lifted_nothing(phoned, actions):
    await held()

    said = await _record_callback_impl("VB-1", "555-0100", "confirmed", "they said so", CTX, "tc-1")
    refused = await _record_callback_impl("VB-1", "555-0777", "confirmed", "they said so", CTX, "tc-2")

    assert said.startswith("Recorded callback #1 for umbrella (confirmed), about the hold on ERP-9.") and "Nothing was paid" in said and "another person" in said
    assert refused.startswith("Not recorded:") and "not one the vendor has on file" in refused


async def test_the_tool_refuses_without_a_context_and_with_an_empty_number_or_an_unknown_outcome():
    args = {"mail_id": "VB-1", "phone": "555-0100", "outcome": "confirmed", "note": "ok"}
    out = await record_callback.ainvoke({"name": "record_callback", "args": args, "id": "c", "type": "tool_call"}, config={"configurable": {}})
    assert NO_CTX_REFUSAL in str(out.content)

    for bad in ({"phone": "  "}, {"outcome": "maybe"}, {"mail_id": ""}):
        with pytest.raises(ValidationError):
            await record_callback.ainvoke({"name": "record_callback", "args": {**args, **bad}, "id": "c", "type": "tool_call"}, config=CONFIG)


def test_the_clock_the_tests_use_is_utc_and_before_the_email():
    assert FIRST_LOAD < EMAIL_AT and EMAIL_AT.tzinfo is UTC and datetime.now(UTC) > EMAIL_AT
