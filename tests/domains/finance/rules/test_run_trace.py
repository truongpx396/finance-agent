"""Tracing money out back to the payment runs (app/domains/finance/rules/run_trace.py, docs/TOOL_PATTERNS.md 199). Pure: no store, no clock.

One run asks for two payments on 2026-12-15; the bank's lines are then read against it. Every case is a thing that happens: the bank prints the reference, it drops it, it pays another amount, it pays twice,
someone pays a vendor by hand, and a payment never shows."""
from datetime import date
from decimal import Decimal

from app.domains.finance.rules.payment_run import RunLine
from app.domains.finance.rules.reconciliation import (
    BankLine,
    Direction,
    VendorDirectory,
)
from app.domains.finance.rules.run_trace import RunPayment, trace

VENDORS = VendorDirectory({"acme": ["Acme Corp", "ACME CORP"], "globex": ["Globex GmbH"]})
DAY = date(2026, 12, 15)
REF_A, REF_G = "abc123abc123-001", "abc123abc123-002"


def pay(ref: str, vendor: str, amount: str, currency="USD", n=1, number="INV-1") -> RunPayment:
    return RunPayment("abc123abc123", DAY, RunLine(n, f"ERP-{n}", number, vendor, vendor.title(), "DE89370400440532013000", Decimal(amount), currency, ref))


PAYMENTS = [pay(REF_A, "acme", "900.00", n=1), pay(REF_G, "globex", "250.00", "EUR", n=2, number="INV-2")]


def bank(i: int, who: str, amount: str, memo="", day=DAY, currency="USD", direction=Direction.OUT) -> BankLine:
    return BankLine(f"B{i}", day, Decimal(amount), currency, memo, who, direction)


def run(lines, as_of=date(2026, 12, 16), payments=PAYMENTS):
    return trace(lines, payments, VENDORS, as_of)


def test_a_line_carrying_the_runs_reference_and_its_amount_is_traced_by_reference():
    result = run([bank(1, "ACME CORP", "900.00", f"INV-1 {REF_A}")])

    assert [(t.bank.id, t.payment.line.end_to_end_id, t.how) for t in result.traced] == [("B1", REF_A, "reference")]
    assert result.problems == 0


def test_a_bank_that_drops_the_reference_is_traced_by_amount_and_payee_within_the_days_around_the_run():
    inside = run([bank(1, "Globex GmbH", "250.00", "INV-2", currency="EUR", day=date(2026, 12, 17))])
    outside = run([bank(1, "Globex GmbH", "250.00", "INV-2", currency="EUR", day=date(2026, 12, 28))])

    assert [t.how for t in inside.traced] == ["amount and payee"]
    assert [ln.id for ln in outside.outside] == ["B1"], "a fortnight later is not this run's payment"


def test_a_payment_to_a_vendor_that_no_run_asked_for_is_outside_and_is_the_line_this_exists_to_find():
    result = run([bank(1, "ACME CORP", "900.00", f"INV-1 {REF_A}"), bank(2, "Acme Corp", "4,000.00".replace(",", ""), "URGENT")])

    assert [ln.id for ln in result.outside] == ["B2"] and result.problems == 1


def test_the_reference_with_another_amount_or_currency_is_a_different_payment_not_a_traced_one():
    result = run([bank(1, "ACME CORP", "9000.00", f"INV-1 {REF_A}"), bank(2, "Globex GmbH", "250.00", f"INV-2 {REF_G}", currency="USD")])

    assert [t.bank.id for t in result.different] == ["B1", "B2"] and result.traced == []


def test_the_same_reference_a_second_time_is_paid_twice():
    result = run([bank(1, "ACME CORP", "900.00", f"INV-1 {REF_A}"), bank(2, "ACME CORP", "900.00", f"INV-1 {REF_A}", day=date(2026, 12, 16))])

    assert [t.bank.id for t in result.traced] == ["B1"] and [t.bank.id for t in result.twice] == ["B2"]


def test_a_second_payment_of_the_same_amount_without_the_reference_is_outside_because_the_runs_one_is_used():
    result = run([bank(1, "ACME CORP", "900.00", f"INV-1 {REF_A}"), bank(2, "ACME CORP", "900.00", "again")])

    assert [ln.id for ln in result.outside] == ["B2"]


def test_money_in_is_ignored_and_money_out_to_someone_who_is_not_a_vendor_is_counted_and_not_judged():
    result = run([bank(1, "ACME CORP", "900.00", direction=Direction.IN), bank(2, "PAYROLL", "50000.00"), bank(3, "BANK FEE", "12.00")])

    assert result.outside == [] and result.other_out == 2 and result.problems == 0


def test_a_run_payment_whose_day_passed_by_more_than_the_grace_with_nothing_on_the_bank_is_unseen_and_not_before():
    soon = run([], as_of=date(2026, 12, 17))
    late = run([bank(1, "ACME CORP", "900.00", f"INV-1 {REF_A}")], as_of=date(2026, 12, 19))

    assert soon.unseen == []
    assert [p.line.end_to_end_id for p in late.unseen] == [REF_G], "the traced payment is seen; the other one never showed"


def test_the_result_does_not_depend_on_the_order_the_lines_arrive_in():
    lines = [bank(2, "ACME CORP", "900.00", "late", day=date(2026, 12, 16)), bank(1, "ACME CORP", "900.00", f"INV-1 {REF_A}")]

    assert [t.bank.id for t in run(lines).traced] == [t.bank.id for t in run(list(reversed(lines))).traced] == ["B1"]
