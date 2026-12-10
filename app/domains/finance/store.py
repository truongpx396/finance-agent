"""Fixed, parameterized queries against `fin_*` (postgres-init/39-finance-ledger.sql). No generated SQL; every statement names `tenant`; one pooled `appdata` connection, as
app/domains/sales/store.py. `async with get_connection()` is one transaction, so `replace_ledger` either replaces the whole ledger or leaves the old one."""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

from app.core.reconciliation import BankLine, Invoice
from app.domains.finance.ports import PendingAction
from app.platform.sql_store import get_connection


async def vendor_names(tenant: str) -> dict[str, list[str]]:
    async with get_connection() as conn:
        cur = await conn.execute("SELECT vendor, name FROM fin_vendor_names WHERE tenant = %s ORDER BY vendor, name", [tenant])
        names: dict[str, list[str]] = defaultdict(list)
        for vendor, name in await cur.fetchall():
            names[vendor].append(name)
        return dict(names)


async def invoices(tenant: str) -> list[Invoice]:
    async with get_connection() as conn:
        cur = await conn.execute("SELECT id, vendor, number, amount, currency FROM fin_invoices WHERE tenant = %s ORDER BY id", [tenant])
        return [Invoice(id, vendor, number, Decimal(amount), currency) for id, vendor, number, amount, currency in await cur.fetchall()]


async def bank_lines(tenant: str, until: date) -> list[BankLine]:
    sql = "SELECT id, posted, amount, currency, memo, counterparty FROM fin_bank_lines WHERE tenant = %s AND posted <= %s ORDER BY posted, id"
    async with get_connection() as conn:
        cur = await conn.execute(sql, [tenant, until])
        return [BankLine(id, posted, Decimal(amount), currency, memo, counterparty) for id, posted, amount, currency, memo, counterparty in await cur.fetchall()]


async def rejected_rows(tenant: str) -> list[tuple[str, str, str]]:
    async with get_connection() as conn:
        cur = await conn.execute("SELECT id, source, reason FROM fin_rejected_rows WHERE tenant = %s ORDER BY id", [tenant])
        return [(id, source, reason) for id, source, reason in await cur.fetchall()]


async def replace_ledger(
    tenant: str,
    vendors: Mapping[str, Sequence[str]],
    invoices: Sequence[Invoice],
    lines: Sequence[BankLine],
    rejected: Sequence[tuple[str, str, str]],
) -> None:
    """The tenant's whole ledger, replaced. Naturally idempotent: the delete and the inserts are one transaction, so a retry converges on the same rows."""
    async with get_connection() as conn:
        await conn.execute("DELETE FROM fin_vendor_names WHERE tenant = %s", [tenant])
        await conn.execute("DELETE FROM fin_invoices WHERE tenant = %s", [tenant])
        await conn.execute("DELETE FROM fin_bank_lines WHERE tenant = %s", [tenant])
        await conn.execute("DELETE FROM fin_rejected_rows WHERE tenant = %s", [tenant])
        for vendor, names in vendors.items():
            for name in names:
                await conn.execute("INSERT INTO fin_vendor_names (tenant, vendor, name) VALUES (%s, %s, %s)", [tenant, vendor, name])
        for inv in invoices:
            await conn.execute(
                "INSERT INTO fin_invoices (tenant, id, vendor, number, amount, currency) VALUES (%s, %s, %s, %s, %s, %s)",
                [tenant, inv.id, inv.vendor, inv.number, inv.amount, inv.currency],
            )
        for ln in lines:
            await conn.execute(
                "INSERT INTO fin_bank_lines (tenant, id, posted, amount, currency, memo, counterparty) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [tenant, ln.id, ln.posted, ln.amount, ln.currency, ln.memo, ln.counterparty],
            )
        for row_id, source, reason in rejected:
            await conn.execute("INSERT INTO fin_rejected_rows (tenant, id, source, reason) VALUES (%s, %s, %s, %s)", [tenant, row_id, source, reason])


async def record_action(
    tenant: str,
    proposed_by: str,
    kind: str,
    invoice_id: str,
    bank_line_id: str | None,
    reason: str,
    amount: Decimal,
    currency: str,
    idempotency_key: str,
    tool_call_id: str,
) -> tuple[int, bool]:
    """One pending action, exactly once at the row. Two keys can refuse the insert: `tool_call_id` (this very call, replayed) and `(tenant, idempotency_key)` (the same decision
    proposed again under a new call id, which `idempotent()` cannot see). Either way nothing is inserted and the row already there is read back."""
    insert = (
        "INSERT INTO fin_pending_actions (tenant, kind, invoice_id, bank_line_id, reason, amount, currency, proposed_by, tool_call_id, idempotency_key) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id"
    )
    async with get_connection() as conn:
        cur = await conn.execute(insert, [tenant, kind, invoice_id, bank_line_id, reason, amount, currency, proposed_by, tool_call_id, idempotency_key])
        row = await cur.fetchone()
        if row is not None:
            return int(row[0]), True
        cur = await conn.execute(
            "SELECT id FROM fin_pending_actions WHERE tenant = %s AND (idempotency_key = %s OR tool_call_id = %s) ORDER BY id LIMIT 1", [tenant, idempotency_key, tool_call_id]
        )
        existing = await cur.fetchone()
    if existing is None:
        raise RuntimeError("a pending action was refused by a constraint but no row holds its keys")  # a CHECK, not a conflict: let the tool's timeout/idempotency layer report it
    return int(existing[0]), False


async def open_actions(tenant: str, kind: str | None = None) -> list[PendingAction]:
    sql = (
        "SELECT id, kind, invoice_id, bank_line_id, reason, amount, currency, proposed_by FROM fin_pending_actions "
        "WHERE tenant = %s AND status = 'open' AND (%s::text IS NULL OR kind = %s) ORDER BY id"
    )
    async with get_connection() as conn:
        cur = await conn.execute(sql, [tenant, kind, kind])
        return [PendingAction(id, k, inv, line, reason, Decimal(amount), ccy, by) for id, k, inv, line, reason, amount, ccy, by in await cur.fetchall()]
