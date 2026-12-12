"""The statement readers against files laid out the way banks lay them out (`scenarios/statements/`, invented content in each bank's published layout).

A reader that works on its own tidy examples proves little; these are the shapes that broke other importers: a name cut at 65 characters across file lines, a counterparty held in a
`/CNTP/` tag, German `SVWZ+` purposes, a CSV that opens with an account summary, a newest-first export, a payer and a payee in separate columns, a batch booking."""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.reconciliation import (
    Direction,
    Invoice,
    Outcome,
    VendorDirectory,
    reconcile,
)
from app.core.statement_files import CSV_PRESETS, CsvOptions, parse_statement_file
from app.core.statements import statement_refusal

FILES = Path(__file__).resolve().parents[2] / "scenarios" / "statements"
USD = CsvOptions(fmt=CSV_PRESETS["us"], account="main", currency="USD", negative_is=Direction.OUT)
WISE = CsvOptions(fmt=CSV_PRESETS["eu-dash"], account="main", currency="EUR", negative_is=Direction.OUT)


def read(name: str, options: CsvOptions | None = None):
    [parsed] = parse_statement_file(name, (FILES / name).read_bytes(), options)
    assert not parsed.unread, parsed.unread
    statement, lines = parsed.for_ledger("main")
    assert statement_refusal(statement, lines) is None  # every file foots: that is what proves the reading
    return parsed


def test_an_ing_statement_names_the_counterparty_in_its_cntp_tag():
    parsed = read("ing-nl-mt940.sta")
    assert (parsed.opening, parsed.closing, len(parsed.lines)) == (Decimal("12500.00"), Decimal("15717.50"), 3)
    assert [(ln.counterparty, ln.memo) for ln in parsed.lines] == [
        ("ACME CORP", "INV-2026-0114 THANK YOU"),
        ("GLOBEX GMBH", "Rechnung INV-0107"),
        ("", "Kosten betaalpakket november"),
    ]


def test_an_abn_amro_statement_cut_at_65_characters_is_put_back_together():
    parsed = read("abn-amro-mt940.sta")  # the name is cut inside a word and the key follows on the next line
    assert [(ln.counterparty, ln.memo, ln.direction) for ln in parsed.lines] == [
        ("ACME CORP", "INV-2026-0115", Direction.IN),
        ("GLOBEX GMBH", "INV-0111 INV-0112", Direction.OUT),
    ]


def test_a_german_statement_gives_the_payers_own_text_after_svwz():
    parsed = read("german-mt940.sta")  # the invoice number is cut across two file lines
    assert (parsed.account, [(ln.counterparty, ln.memo) for ln in parsed.lines]) == (
        "37040044/0532013000",
        [("ACME CORP", "INV-2026-0114 DANKE"), ("GLOBEX GMBH", "INV-0108 RECHNUNG")],
    )


def test_an_iso_camt053_statement_with_a_batch_booking_and_a_fee():
    parsed = read("iso-camt053-eur.xml")
    assert (parsed.account, parsed.opening, parsed.closing, parsed.start, parsed.end) == ("DE89370400440532013000", Decimal("20000.00"), Decimal("20735.00"), date(2026, 11, 1), date(2026, 11, 30))
    assert [(ln.id, ln.counterparty, ln.memo) for ln in parsed.lines] == [
        ("2026110200001", "ACME CORP", "INV-2026-0114"),
        ("2026110500002", "GLOBEX GMBH", "INV-0107"),
        ("2026111200003", "UMBRELLA LOGISTICS", "INV-0201 | INV-0202"),
        ("2026113000004", "", "Kontofuehrungsgebuehr November"),
    ]


def test_a_us_export_that_opens_with_an_account_summary():
    parsed = read("us-bank-with-summary.csv", USD)
    assert (parsed.opening, parsed.closing, len(parsed.lines)) == (Decimal("20000.00"), Decimal("20735.00"), 4)
    assert "zero amount" in parsed.notes[0]  # the "Beginning balance" row moved no money
    assert parsed.lines[0].memo == "ACH CREDIT ACME CORP INV-2026-0114" and parsed.lines[0].counterparty == ""


def test_a_newest_first_export_is_read_oldest_first():
    parsed = read("us-bank-newest-first.csv", USD)
    assert [ln.posted for ln in parsed.lines] == [date(2026, 11, 2), date(2026, 11, 5), date(2026, 11, 12), date(2026, 11, 30)]
    assert parsed.opening == Decimal("20000.00")


def test_a_wise_export_names_the_payer_of_money_in_and_the_payee_of_money_out():
    parsed = read("wise-eur.csv", WISE)
    assert [(ln.id, ln.counterparty, ln.direction) for ln in parsed.lines] == [
        ("TRANSFER-1001", "ACME CORP", Direction.IN),
        ("TRANSFER-1002", "GLOBEX GMBH", Direction.OUT),
        ("CARD-1003", "Example SaaS", Direction.OUT),  # a card payment names its merchant
    ]
    assert (parsed.opening, parsed.closing) == (Decimal("20000.00"), Decimal("21485.00"))


@pytest.mark.parametrize("name", ["ing-nl-mt940.sta", "abn-amro-mt940.sta", "german-mt940.sta", "iso-camt053-eur.xml"])
def test_every_bank_file_is_read_again_to_the_same_lines(name):
    assert read(name).lines == read(name).lines  # the ids come from the file, so a second import adds nothing


def test_what_a_bank_without_a_payee_column_wrote_reconciles_against_the_books():
    """The whole path for the US export: read, foot, then the rules over the same lines. The vendor is in the description, so the match is for a person to look at."""
    parsed = read("us-bank-newest-first.csv", USD)
    vendors = VendorDirectory({"acme": ["Acme Corp"], "globex": ["Globex GmbH"], "umbrella": ["Umbrella Logistics"]})
    invoices = [
        Invoice("ERP-1", "globex", "INV-0107", Decimal("1500.00"), "USD"),
        Invoice("ERP-2", "umbrella", "INV-0201", Decimal("450.00"), "USD"),
        Invoice("ERP-3", "umbrella", "INV-0202", Decimal("300.00"), "USD"),
    ]
    decisions = {d.line_id: d for d in reconcile(list(parsed.lines), invoices, vendors)}
    paid = {ln.memo: decisions[ln.id] for ln in parsed.lines if ln.direction is Direction.OUT}
    assert paid["CHECK 1042 GLOBEX GMBH INV-0107"].outcome is Outcome.MATCHED and paid["CHECK 1042 GLOBEX GMBH INV-0107"].needs_review
    assert paid["WIRE OUT UMBRELLA LOGISTICS INV-0201 INV-0202"].invoice_ids == ("ERP-2", "ERP-3")
    assert paid["MONTHLY SERVICE FEE"].outcome is Outcome.UNMATCHED  # a bank fee is nobody's invoice: it is left for a person, not forced
