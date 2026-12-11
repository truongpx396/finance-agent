"""The finance ledger's import and its guard against a REAL Postgres (app/domains/finance/store.py, postgres-init/39-finance-ledger.sql and 40-finance-actions.sql).

The fake-cursor tests pin the statements and tests/fakes/ledger.py copies the rules; this runs them: `ON CONFLICT` keeping a posted bank line, the `xmax` test that tells an
inserted invoice from an updated one, and the open-action check that shares a transaction with the delete. Self-skips (never fails) without Docker, like every `integration` test."""
import uuid
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from app.core.reconciliation import BankLine, Invoice
from app.domains.finance import store
from app.domains.finance.ports import LedgerInUseError
from tests.containers import ensure_postgres
from tests.integration.schema_reapply import reapply

pytestmark = pytest.mark.integration

VENDORS = {"acme": ["Acme Corp"]}
INV = Invoice("ERP-1", "acme", "INV-0001", Decimal("100.00"), "USD")
LINE = BankLine("B-1", date(2026, 11, 2), Decimal("100.00"), "USD", "INV-0001", "ACME CORP")


@pytest.fixture
def appdata_url() -> str:
    return ensure_postgres()["appdata_database_url"]  # a sync fixture: the helper runs its own loop


@pytest.fixture
async def ledger(monkeypatch, appdata_url):
    for script in ("39-finance-ledger.sql", "40-finance-actions.sql"):
        await reapply(appdata_url, script)  # the cached container may predate them; twice is safe

    @asynccontextmanager
    async def get_connection():
        async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
            yield conn

    monkeypatch.setattr(store, "get_connection", get_connection)
    return store


def _tenant() -> str:
    return f"t-{uuid.uuid4().hex}"


async def _open_action(ledger, tenant: str, invoice_id: str, line_id: str | None = None) -> int:
    action_id, created = await ledger.record_action(
        tenant, "agent", "hold_payment", invoice_id, line_id, "likely_duplicate", Decimal("100.00"), "USD", f"hold:{invoice_id}:{line_id}", f"call-{uuid.uuid4().hex}"
    )
    assert created
    return action_id


async def test_importing_the_same_statement_twice_leaves_one_row_of_each(ledger):
    tenant = _tenant()

    first = await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    again = await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])

    assert (first.lines_added, first.invoices_added) == (1, 1)
    assert (again.lines_added, again.lines_unchanged, again.lines_conflicting, again.invoices_added, again.invoices_unchanged) == (0, 1, (), 0, 1)
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [LINE]
    assert await ledger.invoices(tenant) == [INV]


async def test_a_posted_line_that_arrives_with_another_amount_is_kept_and_reported(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [], [LINE], [])
    rewritten = BankLine("B-1", date(2026, 11, 2), Decimal("999.00"), "USD", "INV-0001", "ACME CORP")

    result = await ledger.import_ledger(tenant, VENDORS, [], [rewritten], [])

    assert result.lines_conflicting == ("B-1",)
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [LINE]


async def test_a_changed_invoice_is_updated_and_the_open_action_on_it_is_listed_to_recheck(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [], [])
    action = await _open_action(ledger, tenant, "ERP-1")
    corrected = Invoice("ERP-1", "acme", "INV-0001", Decimal("120.00"), "USD")

    result = await ledger.import_ledger(tenant, VENDORS, [corrected], [], [])

    assert (result.invoices_added, result.invoices_changed, result.actions_to_recheck) == (0, ("ERP-1",), (action,))
    assert await ledger.invoices(tenant) == [corrected]


async def test_an_alias_is_never_moved_to_another_vendor_by_an_import(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [], [], [])

    await ledger.import_ledger(tenant, {"initech": ["Acme Corp"]}, [], [], [])

    assert await ledger.vendor_names(tenant) == VENDORS


async def test_a_row_that_read_badly_before_and_reads_now_is_no_longer_excluded(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [], [], [("B-1", "bank_a", "amount is missing")])
    assert await ledger.rejected_rows(tenant) == [("B-1", "bank_a", "amount is missing")]

    await ledger.import_ledger(tenant, VENDORS, [], [LINE], [])

    assert await ledger.rejected_rows(tenant) == []


async def test_replace_refuses_and_changes_nothing_while_an_open_action_points_at_a_row_it_would_remove(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    action = await _open_action(ledger, tenant, "ERP-1", "B-1")

    with pytest.raises(LedgerInUseError, match=str(action)):
        await ledger.replace_ledger(tenant, VENDORS, [], [], [])

    assert await ledger.invoices(tenant) == [INV]
    assert await ledger.bank_lines(tenant, date(2026, 12, 31)) == [LINE]


async def test_replace_goes_ahead_when_every_row_an_open_action_points_at_is_still_there(ledger):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [LINE], [])
    await _open_action(ledger, tenant, "ERP-1", "B-1")
    extra = Invoice("ERP-2", "acme", "INV-0002", Decimal("5.00"), "USD")

    await ledger.replace_ledger(tenant, VENDORS, [INV, extra], [LINE], [])

    assert [i.id for i in await ledger.invoices(tenant)] == ["ERP-1", "ERP-2"]


async def test_a_closed_action_does_not_hold_a_replacement_back(ledger, appdata_url):
    tenant = _tenant()
    await ledger.import_ledger(tenant, VENDORS, [INV], [], [])
    action = await _open_action(ledger, tenant, "ERP-1")
    async with await psycopg.AsyncConnection.connect(appdata_url) as conn:
        await conn.execute("UPDATE fin_pending_actions SET status = 'released' WHERE id = %s AND tenant = %s", [action, tenant])

    await ledger.replace_ledger(tenant, VENDORS, [], [], [])

    assert await ledger.invoices(tenant) == []


async def test_one_tenants_import_touches_none_of_anothers_rows_with_the_same_ids(ledger):
    mine, other = _tenant(), _tenant()
    await ledger.import_ledger(other, VENDORS, [INV], [LINE], [])

    result = await ledger.import_ledger(mine, VENDORS, [INV], [LINE], [])

    assert (result.lines_added, result.invoices_added) == (1, 1), "the same ids in another tenant are new rows here, not conflicts"
    await ledger.replace_ledger(mine, VENDORS, [], [], [])
    assert await ledger.invoices(other) == [INV] and await ledger.bank_lines(other, date(2026, 12, 31)) == [LINE]
