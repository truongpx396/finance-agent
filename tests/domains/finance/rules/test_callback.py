"""The callback rule (app/domains/finance/rules/callback.py): which numbers a callback may go to, and when a recorded call lets a hold for changed bank details be lifted.

Pure, no store and no clock: the email arrives at EMAIL and every number's age is read against it."""
from datetime import UTC, datetime, timedelta

import pytest

from app.domains.finance.rules.callback import (
    Callback,
    Contact,
    callback_numbers,
    callback_refusal,
    normalize_email,
    normalize_phone,
    recent_changes,
    release_refusal,
)

EMAIL = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
WEEK = timedelta(days=7)
LONG_AGO = datetime(2026, 9, 1, tzinfo=UTC)

ORIGINAL = Contact("phone", "5550100", LONG_AGO, baseline=True)
CHANGED_LAST_WEEK = Contact("phone", "5559999", EMAIL - timedelta(days=2))
CHANGED_MONTHS_AGO = Contact("phone", "5550123", EMAIL - timedelta(days=40))
ADDED_AFTER = Contact("phone", "5558888", EMAIL + timedelta(hours=1))
ALL = [ORIGINAL, CHANGED_LAST_WEEK, CHANGED_MONTHS_AGO, ADDED_AFTER, Contact("email", "ap@acme.example", LONG_AGO, baseline=True)]


def call(phone="5550100", by="maya", confirmed=True, at=EMAIL + timedelta(hours=3)) -> Callback:
    return Callback(phone, by, at, confirmed)


@pytest.mark.parametrize(
    ("raw", "number"),
    [("555-0100", "5550100"), ("+1 (555) 010-0100", "+15550100100"), ("1 555 010 0100", "15550100100"), ("  ", ""), ("12", ""), ("call us", "")],
)
def test_a_phone_number_is_its_digits_and_a_leading_plus_and_a_few_digits_are_not_a_number(raw, number):
    assert normalize_phone(raw) == number


@pytest.mark.parametrize(("raw", "email"), [(" AP@Acme.Example ", "ap@acme.example"), ("not an email", ""), ("a@b", "")])
def test_an_email_is_lower_case_and_must_look_like_one(raw, email):
    assert normalize_email(raw) == email


def test_only_numbers_on_file_before_the_email_and_old_enough_may_be_called():
    numbers = callback_numbers(ALL, EMAIL, WEEK)

    assert [c.value for c in numbers] == ["5550100", "5550123"], "the first load, and one that is more than a week older than the email"
    assert "5559999" not in [c.value for c in numbers], "changed two days before the email: the attack in two steps"
    assert "5558888" not in [c.value for c in numbers], "added after the email"


def test_without_the_emails_time_no_number_may_be_called():
    assert callback_numbers(ALL, None, WEEK) == []


def test_a_minimum_age_of_zero_trusts_anything_on_file_before_the_email():
    assert [c.value for c in callback_numbers(ALL, EMAIL, timedelta(0))] == ["5550100", "5550123", "5559999"]


def test_a_phone_or_email_changed_shortly_before_the_request_is_a_recent_change_and_the_first_load_never_is():
    changed = recent_changes([*ALL, Contact("email", "new@acme.example", EMAIL - timedelta(days=3))], EMAIL, timedelta(days=30))

    assert [(c.kind, c.value) for c in changed] == [("phone", "5559999"), ("email", "new@acme.example")]
    assert recent_changes(ALL, None, timedelta(days=30)) == []


@pytest.mark.parametrize(
    ("phone", "reason"),
    [
        ("5550100", None),
        ("555-0100", None),
        ("5550777", "not one the vendor has on file"),
        ("5559999", "less than 7 day(s) before the email"),
        ("5558888", "after the email arrived"),
        ("no", "not a phone number"),
    ],
)
def test_a_callback_is_recorded_only_to_a_number_the_books_held_before_the_email(phone, reason):
    refusal = callback_refusal(phone, ALL, EMAIL, WEEK)

    assert (refusal is None) if reason is None else (reason in (refusal or ""))


def test_a_callback_cannot_be_recorded_when_the_emails_time_is_not_known():
    assert "arrival time" in (callback_refusal("5550100", ALL, None, WEEK) or "")


def release(callback, **over) -> str | None:
    args = {"callback": callback, "contacts": ALL, "email_received": EMAIL, "min_age": WEEK, "releaser": "sam", **over}
    return release_refusal(**args)


def test_a_hold_is_lifted_after_a_confirmed_call_to_a_number_on_file_by_another_person():
    assert release(call()) is None


def test_no_call_recorded_is_refused_and_says_what_to_do():
    assert "record_callback" in (release(None) or "")


def test_a_vendor_who_says_it_did_not_ask_ends_the_matter():
    refusal = release(call(confirmed=False))

    assert "did not ask for this change" in (refusal or "") and "maya" in (refusal or "")


def test_a_call_to_a_number_that_does_not_count_does_not_release_even_if_it_was_confirmed():
    assert "does not count" in (release(call(phone="5559999")) or "")
    assert "does not count" in (release(call(phone="5550777")) or "")


def test_the_person_who_recorded_the_call_cannot_also_lift_the_hold():
    refusal = release(call(by="sam"))

    assert "second person" in (refusal or "")


def test_the_decision_is_the_same_every_time_it_is_asked():
    assert [release(call()) for _ in range(3)] == [None, None, None]
