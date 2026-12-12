"""The two files that leave the finance module (`app/domains/finance/export.py`): their columns, their amounts in each currency's own decimals, and a spreadsheet's formulas kept out of them."""
import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.domains.finance.export import (
    HOLDS_HEADER,
    JOURNAL_HEADER,
    HoldRow,
    JournalRow,
    amount_text,
    holds_csv,
    journal_csv,
    safe_cell,
)

AT = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)


@pytest.mark.parametrize("text", ["=1+1", "+44 20 7946 0958", "-cmd|' /C calc'!A0", "@SUM(A1)", "\tTAB", "\rCR"])
def test_a_cell_a_spreadsheet_would_run_is_written_as_text(text):
    assert safe_cell(text) == "'" + text


@pytest.mark.parametrize("text", ["Acme Corp", "ERP-12", "", "a=b", "1,000"])
def test_an_ordinary_cell_is_left_alone(text):
    assert safe_cell(text) == text


@pytest.mark.parametrize(("amount", "currency", "text"), [(Decimal("1180"), "USD", "1180.00"), (Decimal("5000"), "JPY", "5000"), (Decimal("1234567.5"), "EUR", "1234567.50"), (Decimal("1"), "XXX", "1.00")])
def test_amounts_have_the_currencys_own_decimals_and_no_thousands_separator(amount, currency, text):
    assert amount_text(amount, currency) == text


def test_the_holds_file_has_its_columns_and_keeps_a_hostile_vendor_name_as_text():
    row = HoldRow(4, "ERP-9", "INV-9", "=HYPERLINK(\"http://evil\")", Decimal("250.00"), "USD", "bank_details_changed", "mail:VB-1", "controller", AT)

    [header, line] = list(csv.reader(io.StringIO(holds_csv([row]))))

    assert tuple(header) == HOLDS_HEADER
    assert line == ["ERP-9", "INV-9", "'=HYPERLINK(\"http://evil\")", "250.00", "USD", "bank_details_changed", "mail:VB-1", "controller", "4", "2026-12-11T09:30:00+00:00"]


def test_an_empty_holds_file_is_just_the_header_so_a_run_can_tell_nothing_is_held_from_a_file_that_failed_to_arrive():
    assert holds_csv([]) == ",".join(HOLDS_HEADER) + "\n"


def test_the_journal_file_carries_the_key_the_erp_uses_to_skip_what_it_has_seen_and_the_difference_signed():
    row = JournalRow(7, "ERP-102", "INV-102", "acme", "A0082", date(2026, 11, 20), "main", Decimal("1495.00"), Decimal("1500.00"), "USD", "fee_netted", "controller", AT)

    [header, line] = list(csv.reader(io.StringIO(journal_csv([row]))))

    assert tuple(header) == JOURNAL_HEADER and header[0] == "action_id"
    assert line[0] == "7" and line[5] == "2026-11-20" and line[7:10] == ["1495.00", "1500.00", "5.00"]


def test_a_difference_below_zero_stays_a_number_and_is_not_made_text():
    row = JournalRow(1, "I", "N", "v", "L", date(2026, 11, 1), "main", Decimal("101.00"), Decimal("100.00"), "USD", "matched", "p", None)

    assert list(csv.reader(io.StringIO(journal_csv([row]))))[1][9] == "-1.00"
