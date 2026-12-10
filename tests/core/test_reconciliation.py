"""The reconciliation core's rules, one trap each. Pure: no store, no model, no clock."""
from datetime import date
from decimal import Decimal

import pytest

from app.core.reconciliation import (
    SOURCE_FORMATS,
    BankLine,
    Invoice,
    Outcome,
    RowError,
    VendorDirectory,
    clean_bank_rows,
    find_duplicate_invoices,
    invoice_key,
    memo_invoice_keys,
    normalize_name,
    parse_amount,
    parse_date,
    reconcile,
)

VENDORS = VendorDirectory({"acme": ["Acme Corp", "ACME CORPORATION LTD"], "globex": ["Globex Pte Ltd", "GLOBEX SINGAPORE"], "initech": ["Initech Inc"]})


def inv(n: int, vendor: str = "acme", amount: str = "100.00", currency: str = "USD", number: str | None = None) -> Invoice:
    return Invoice(f"ERP-{n}", vendor, number or f"INV-{n:04d}", Decimal(amount), currency)


def line(n: int, amount: str, memo: str, payer: str = "ACME CORP", day: int = 1, currency: str = "USD") -> BankLine:
    return BankLine(f"L{n}", date(2026, 11, day), Decimal(amount), currency, memo, payer)


def test_the_same_day_is_read_by_each_banks_own_format():
    # 03/04/2026 is 3 April for one bank and 4 March for another; the format is a per-source rule, never a guess.
    assert parse_date("03/04/2026", SOURCE_FORMATS["bank_b"]) == date(2026, 4, 3)
    assert parse_date("2026-04-03", SOURCE_FORMATS["bank_a"]) == date(2026, 4, 3)
    with pytest.raises(RowError):
        parse_date("2026-04-03", SOURCE_FORMATS["bank_b"])


@pytest.mark.parametrize(
    ("raw", "currency", "source", "expected"),
    [("1,240.50", "USD", "bank_a", "1240.50"), ("1.240,50", "USD", "bank_b", "1240.50"), ("12.000.000", "VND", "bank_b", "12000000")],
)
def test_amounts_are_read_with_the_banks_separators(raw, currency, source, expected):
    assert parse_amount(raw, currency, SOURCE_FORMATS[source]) == Decimal(expected)


@pytest.mark.parametrize(("raw", "currency"), [("", "USD"), ("abc", "USD"), ("1.50", "VND"), ("0.00", "USD"), ("5.00", "EUR")])
def test_an_amount_that_cannot_be_a_payment_is_refused_not_repaired(raw, currency):
    with pytest.raises(RowError):
        parse_amount(raw, currency, SOURCE_FORMATS["bank_a"])


def test_excluded_rows_are_counted_and_explained():
    rows = [
        {"id": "1", "date": "2026-11-02", "amount": "10.00", "currency": "USD", "memo": "x", "counterparty": "y"},
        {"id": "2", "date": "2026-11-02", "amount": "", "currency": "USD", "memo": "x", "counterparty": "y"},
    ]
    cleaned = clean_bank_rows("bank_a", rows)
    assert [ln.id for ln in cleaned.lines] == ["1"]
    assert cleaned.summary() == "bank_a: 1 of 2 rows excluded: 2 (amount is missing)"


def test_one_invoice_is_one_invoice_however_it_is_written():
    assert invoice_key("INV-0042") == invoice_key("42") == invoice_key("0042") == 42
    assert memo_invoice_keys("PMT ACME INV 42") == [42]
    assert memo_invoice_keys("Payment for invoice #0042") == [42]
    assert memo_invoice_keys("42") == [42]
    assert memo_invoice_keys("PMT ACME INV 00") == []  # a memo the bank cut short names nothing
    assert memo_invoice_keys("INV-0042 inv 42") == [42]
    assert memo_invoice_keys("INV-0042 INV-0043") == [42, 43]


def test_company_names_differ_only_in_legal_form():
    assert normalize_name("ACME CORPORATION LTD") == normalize_name("Acme Corp.") == "acme"


def test_a_name_is_taken_for_a_vendor_only_when_it_is_close_to_one():
    assert VENDORS.resolve("GLOBEX SNGAPORE") == ("globex", "fuzzy")
    assert VENDORS.resolve("Acme Corp SG") == ("acme", "alias")
    assert VENDORS.resolve("RANDOM TRADING LLC") is None


def test_one_name_under_two_vendors_is_refused_at_load():
    with pytest.raises(ValueError, match="both"):
        VendorDirectory({"a": ["Acme Corp"], "b": ["ACME CORPORATION"]})


def test_exact_amount_and_number_is_a_clean_match():
    [d] = reconcile([line(1, "100.00", "INV-0001")], [inv(1)], VENDORS)
    assert (d.outcome, d.invoice_ids, d.needs_review) == (Outcome.MATCHED, ("ERP-1",), False)
    assert "invoice number 1 in the memo" in d.reason


def test_a_payment_from_another_vendor_is_not_matched_to_the_named_invoice():
    [d] = reconcile([line(1, "100.00", "INV-0001", payer="INITECH INC")], [inv(1, "acme")], VENDORS)
    assert d.outcome is Outcome.UNMATCHED
    assert "belongs to acme" in d.reason


def test_a_small_shortfall_is_a_fee_and_a_large_one_a_partial_payment():
    fee, partial = reconcile([line(1, "98.50", "INV-0001"), line(2, "40.00", "INV-0002")], [inv(1), inv(2)], VENDORS)
    assert (fee.outcome, fee.residual) == (Outcome.FEE_NETTED, Decimal("1.50"))
    assert (partial.outcome, partial.residual) == (Outcome.PARTIAL, Decimal("60.00"))
    assert fee.needs_review
    assert partial.needs_review


def test_the_fee_allowance_has_a_cap_so_a_big_invoice_cannot_hide_a_real_shortfall():
    [d] = reconcile([line(1, "98000.00", "INV-0001")], [inv(1, amount="100000.00")], VENDORS)  # 2% short, 2000 USD
    assert d.outcome is Outcome.PARTIAL


def test_two_parts_settle_an_invoice_and_a_third_payment_is_a_duplicate():
    first, second, third = reconcile(
        [line(1, "60.00", "INV-0001", day=1), line(2, "40.00", "INV 1", day=2), line(3, "40.00", "1", day=3)], [inv(1)], VENDORS
    )
    assert [first.outcome, second.outcome, third.outcome] == [Outcome.PARTIAL, Outcome.MATCHED, Outcome.DUPLICATE]
    assert "completes it" in second.reason
    assert "already settled by L2" in third.reason


def test_without_an_invoice_number_only_a_single_open_invoice_of_that_amount_matches():
    [one] = reconcile([line(1, "100.00", "PMT ACME")], [inv(1)], VENDORS)
    assert (one.outcome, one.invoice_ids) == (Outcome.MATCHED, ("ERP-1",))
    [two] = reconcile([line(1, "100.00", "PMT ACME")], [inv(1), inv(2)], VENDORS)
    assert two.outcome is Outcome.UNMATCHED
    assert "2 open invoices of that amount" in two.reason


def test_a_fuzzy_vendor_name_matches_but_is_left_for_a_person_to_confirm():
    [d] = reconcile([line(1, "100.00", "INV-0001", payer="GLOBEX SNGAPORE")], [inv(1, "globex")], VENDORS)
    assert (d.outcome, d.needs_review) == (Outcome.MATCHED, True)


def test_a_payment_covering_two_invoices_is_split_by_a_person_not_guessed():
    [d] = reconcile([line(1, "200.00", "INV-0001 INV-0002")], [inv(1), inv(2)], VENDORS)
    assert d.outcome is Outcome.UNMATCHED


def test_overpayment_is_never_applied():
    [d] = reconcile([line(1, "110.00", "INV-0001")], [inv(1)], VENDORS)
    assert d.outcome is Outcome.UNMATCHED
    assert "more than the 100.00 still open" in d.reason


def test_an_invoice_in_another_currency_is_not_the_one_named():
    [d] = reconcile([line(1, "100.00", "INV-0001", currency="SGD")], [inv(1, currency="USD")], VENDORS)
    assert d.outcome is Outcome.UNMATCHED


def test_the_same_bill_entered_twice_is_found_whatever_the_number_looks_like():
    twins = find_duplicate_invoices([inv(1, number="INV-0042"), inv(2, number="42"), inv(3, "initech", number="42"), inv(4, number="INV-0043")])
    assert [[i.id for i in g] for g in twins] == [["ERP-1", "ERP-2"]]


def test_decisions_come_in_posting_order_whatever_order_the_lines_arrive_in():
    decisions = reconcile([line(2, "40.00", "INV 1", day=2), line(1, "60.00", "INV-0001", day=1)], [inv(1)], VENDORS)
    assert [d.line_id for d in decisions] == ["L1", "L2"]
