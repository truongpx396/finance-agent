"""The demo's data and its made-up bank (scripts/tools/finance_demo.py): every file it writes is read by the real readers, and the statement foots.

The data is invented. What is held here is that the demo's files are not hand-edited text that drifts from the code: the vendor list gives each vendor its phone, the bills read with nothing left unread,
the accounts are valid IBANs, the paying account passes the same check a setting does, and a statement made for a run is accepted by the importer and read back as the same payments."""
from datetime import date
from decimal import Decimal

import pytest

from app.domains.finance.rules.ledger_files import (
    InvoiceOptions,
    read_invoice_file,
    read_vendor_contacts,
)
from app.domains.finance.rules.payment_run import parse_payer_accounts
from app.domains.finance.rules.payment_screen import iban_checksum_fails
from app.domains.finance.rules.statement_files import CSV_PRESETS
from app.domains.finance.statement_import import check_statement_file
from scripts.tools import finance_demo as demo


def test_the_vendor_list_gives_every_vendor_a_phone_and_an_email_and_the_bill_export_reads_as_a_real_one_does():
    contacts = read_vendor_contacts("vendors.csv", demo.vendors_csv().encode())
    bills = read_invoice_file("bills.csv", demo.bills_csv().encode(), InvoiceOptions(fmt=CSV_PRESETS["de"], currency="EUR"))

    assert set(contacts) == {v[0] for v in demo.VENDORS} and all({k for k, _ in pairs} == {"phone", "email"} for pairs in contacts.values())
    assert len(bills.invoices) == 6 and bills.unread == () and {i.vendor for i in bills.invoices} <= set(contacts)
    assert [why for _, why in bills.left_out] == ["status 'Voided': not a live bill", "a total line"], "an export has rows that are not bills: they are left out and said"
    assert [i.id for i in bills.invoices if not i.number] == ["B-4410"] and any("have no number" in n for n in bills.notes)
    assert {(i.number, i.amount) for i in bills.invoices if i.id in ("B-5001", "B-5003")} == {("INV-5001", Decimal("1240.00")), ("5001", Decimal("1240.00"))}, "one bill twice, its number written two ways"


def test_every_account_and_the_paying_account_are_ibans_with_correct_check_digits():
    assert not any(iban_checksum_fails(account) for _, account, _ in demo.accounts()) and len(demo.accounts()) == 3
    assert parse_payer_accounts(f"EUR={demo.ACCOUNT_IBAN}")["EUR"].iban == demo.ACCOUNT_IBAN


def test_a_statement_for_a_run_foots_and_reads_back_as_the_same_payments_with_the_runs_reference_whole():
    payments = [("Marlowe Print", Decimal("420.00"), "INV-7710 abc123abc123-001", "GB82WEST12345698765432"), ("Hollis Freight", Decimal("2300.00"), "INV-3302 abc123abc123-002", "")]

    checked = check_statement_file("s.sta", demo.bank_statement(payments, day=date(2026, 12, 15)).encode())

    assert checked.ok and checked.statements[0].statement.closing == Decimal("22280.00")
    assert [(ln.counterparty, ln.amount, ln.memo) for ln in checked.statements[0].lines] == [(p.upper(), a, m) for p, a, m, _ in payments], "a reference cut across two subfields is put back whole, and the payee is in the capitals a bank prints"
    assert [ln.counterparty_account for ln in checked.statements[0].lines] == ["GB82WEST12345698765432", ""], "the bank prints the payee's account where it has one"


def test_a_payment_nobody_asked_for_is_part_of_the_statement_and_a_malformed_entry_is_refused():
    out = demo.parse_outside(["PayStream=1240.00=URGENT", "Marlowe Print=5.00"])

    assert out == [("PayStream", Decimal("1240.00"), "URGENT", ""), ("Marlowe Print", Decimal("5.00"), "URGENT", "")]
    assert demo.parse_outside(["PayStream=1240.00=URGENT=nl91 abna 0417 1643 00"]) == [("PayStream", Decimal("1240.00"), "URGENT", "NL91ABNA0417164300")]
    with pytest.raises(SystemExit, match="Vendor=amount=memo"):
        demo.parse_outside(["PayStream"])


def test_a_redirect_changes_only_the_named_payees_account_and_a_name_that_matches_nothing_is_refused():
    run = [("Marlowe Print", Decimal("420.00"), "INV-7710 r-001", "GB82WEST12345698765432"), ("Hollis Freight", Decimal("2300.00"), "INV-3302 r-002", "FR1420041010050500013M02606")]

    moved = demo.redirect(run, ["Marlowe Print=nl91 abna 0417 1643 00"])

    assert [p[3] for p in moved] == ["NL91ABNA0417164300", "FR1420041010050500013M02606"]
    with pytest.raises(SystemExit, match="marlowe prnt"):
        demo.redirect(run, ["Marlowe Prnt=NL91ABNA0417164300"])
    with pytest.raises(SystemExit, match="Vendor=IBAN"):
        demo.redirect(run, ["Marlowe Print"])


def test_the_files_command_writes_what_the_functions_return(tmp_path):
    demo.main(["files", str(tmp_path)])

    assert (tmp_path / "vendors.csv").read_text(encoding="utf-8") == demo.vendors_csv() and (tmp_path / "bills.csv").read_text(encoding="utf-8") == demo.bills_csv()
    assert (tmp_path / "vendors-moved.csv").read_text(encoding="utf-8") == demo.vendors_csv(moved=True)


def test_the_moved_vendor_list_differs_from_the_first_in_one_phone_and_nothing_else():
    first, moved = demo.vendors_csv().splitlines(), demo.vendors_csv(moved=True).splitlines()

    assert [(a, b) for a, b in zip(first, moved, strict=True) if a != b] == [(next(a for a in first if a.startswith('"PayStream"')), next(b for b in moved if b.startswith('"PayStream"')))]
    assert "+44 20 7946 0999" in "".join(moved) and "+44 20 7946 0999" not in "".join(first)


def test_drop_puts_vendors_bills_and_statements_in_their_folders_and_never_a_runs_own_file_back_as_a_batch(tmp_path, monkeypatch):
    from app.ports.outbound import storage
    from tests.fakes.documents import InMemoryObjectStore

    for name in ("vendors.csv", "bills.csv", "dec15.sta", "run-abc.xml", "notes.txt", "batch-1.csv"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    store = InMemoryObjectStore()
    monkeypatch.setattr(demo, "wire", lambda: None)

    with storage.object_store.overriding(store):
        put = demo._drop(tmp_path)

    assert sorted(put) == [
        "finance-drop/inbox/batches/batch-1.csv",
        "finance-drop/inbox/bills/bills.csv",
        "finance-drop/inbox/statements/dec15.sta",
        "finance-drop/inbox/vendors/vendors.csv",
    ] and sorted(store.objects) == sorted(put)


def test_the_phone_swap_is_dropped_only_when_named_never_with_a_directory_where_it_would_sort_first_and_be_the_baseline(tmp_path, monkeypatch):
    from app.ports.outbound import storage
    from tests.fakes.documents import InMemoryObjectStore

    demo.main(["files", str(tmp_path)])
    monkeypatch.setattr(demo, "wire", lambda: None)

    by_directory, by_name = InMemoryObjectStore(), InMemoryObjectStore()
    with storage.object_store.overriding(by_directory):
        demo._drop(tmp_path)
    with storage.object_store.overriding(by_name):
        put = demo._drop(tmp_path / demo.SWAP_FILE)

    assert "finance-drop/inbox/vendors/vendors-moved.csv" not in by_directory.objects
    assert put == ["finance-drop/inbox/vendors/vendors-moved.csv"] and list(by_name.objects) == put
    assert by_name.objects[put[0]] == demo.vendors_csv(moved=True).encode("utf-8")


def test_the_demo_ledger_belongs_to_the_tenant_the_demos_people_sign_in_to():
    """It was `maildemo` after the people moved to `ecorp`: `make finance-demo-accounts` filled a ledger that `ethan` and `lead` cannot see."""
    from scripts.mail_scenarios.demo import load_personas

    assert demo.TENANT == load_personas().organization
