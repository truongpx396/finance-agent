"""Fixed, parameterized queries against `fin_*` (postgres-init/39-finance-ledger.sql). No generated SQL; every statement names `tenant`; one pooled `appdata` connection, as
app/domains/sales/store.py. `async with get_connection()` is one transaction, so an import or a replacement either lands whole or leaves the old ledger."""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

from app.core.reconciliation import BankLine, Direction, Invoice, InvoiceKind
from app.domains.finance.ports import ImportResult, LedgerInUseError, PendingAction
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
        cur = await conn.execute("SELECT id, vendor, number, amount, currency, kind, issued, due FROM fin_invoices WHERE tenant = %s ORDER BY id", [tenant])
        return [Invoice(id, vendor, number, Decimal(amount), currency, InvoiceKind(kind), issued, due) for id, vendor, number, amount, currency, kind, issued, due in await cur.fetchall()]


async def bank_lines(tenant: str, until: date) -> list[BankLine]:
    sql = "SELECT id, posted, amount, currency, memo, counterparty, direction, account FROM fin_bank_lines WHERE tenant = %s AND posted <= %s ORDER BY posted, id"
    async with get_connection() as conn:
        cur = await conn.execute(sql, [tenant, until])
        return [BankLine(id, posted, Decimal(amount), currency, memo, counterparty, Direction(direction), account) for id, posted, amount, currency, memo, counterparty, direction, account in await cur.fetchall()]


async def rejected_rows(tenant: str) -> list[tuple[str, str, str]]:
    async with get_connection() as conn:
        cur = await conn.execute("SELECT id, source, reason FROM fin_rejected_rows WHERE tenant = %s ORDER BY id", [tenant])
        return [(id, source, reason) for id, source, reason in await cur.fetchall()]


async def import_ledger(
    tenant: str,
    vendors: Mapping[str, Sequence[str]],
    invoices: Sequence[Invoice],
    lines: Sequence[BankLine],
    rejected: Sequence[tuple[str, str, str]],
) -> ImportResult:
    """Adds what is new and deletes nothing, so no open action can be orphaned. Idempotent on the ids (a retry or an overlapping export adds nothing twice): a bank line is
    keyed by the bank's own id and kept as it is (`DO NOTHING`; one that differs is reported, not overwritten), an invoice by the ERP's and updated when it differs, an alias
    never moves to another vendor."""
    async with get_connection() as conn:
        for vendor, names in vendors.items():
            for name in names:
                await conn.execute("INSERT INTO fin_vendor_names (tenant, vendor, name) VALUES (%s, %s, %s) ON CONFLICT (tenant, name) DO NOTHING", [tenant, vendor, name])
        invoices_added, invoices_unchanged, invoices_changed = 0, 0, []
        for inv in invoices:
            cur = await conn.execute(
                "INSERT INTO fin_invoices (tenant, id, vendor, number, amount, currency, kind, issued, due) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (tenant, id) DO UPDATE SET vendor = EXCLUDED.vendor, number = EXCLUDED.number, amount = EXCLUDED.amount, currency = EXCLUDED.currency, "
                "kind = EXCLUDED.kind, issued = EXCLUDED.issued, due = EXCLUDED.due "
                "WHERE (fin_invoices.vendor, fin_invoices.number, fin_invoices.amount, fin_invoices.currency, fin_invoices.kind, fin_invoices.issued, fin_invoices.due) "
                "IS DISTINCT FROM (EXCLUDED.vendor, EXCLUDED.number, EXCLUDED.amount, EXCLUDED.currency, EXCLUDED.kind, EXCLUDED.issued, EXCLUDED.due) "
                "RETURNING (xmax = 0)",  # xmax is 0 on a row this statement inserted, and not on one it updated; an unchanged row returns nothing
                [tenant, inv.id, inv.vendor, inv.number, inv.amount, inv.currency, inv.kind.value, inv.issued, inv.due],
            )
            row = await cur.fetchone()
            if row is None:
                invoices_unchanged += 1
            elif row[0]:
                invoices_added += 1
            else:
                invoices_changed.append(inv.id)
        lines_added, already_there = 0, []
        for ln in lines:
            cur = await conn.execute(
                "INSERT INTO fin_bank_lines (tenant, id, posted, amount, currency, memo, counterparty, direction, account) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (tenant, id) DO NOTHING RETURNING id",
                [tenant, ln.id, ln.posted, ln.amount, ln.currency, ln.memo, ln.counterparty, ln.direction.value, ln.account],
            )
            if await cur.fetchone() is None:
                already_there.append(ln)
            else:
                lines_added += 1
        conflicting: list[str] = []
        if already_there:
            cur = await conn.execute(
                "SELECT id, posted, amount, currency, memo, counterparty, direction, account FROM fin_bank_lines WHERE tenant = %s AND id = ANY(%s)",
                [tenant, [ln.id for ln in already_there]],
            )
            kept = {row[0]: BankLine(row[0], row[1], Decimal(row[2]), row[3], row[4], row[5], Direction(row[6]), row[7]) for row in await cur.fetchall()}
            conflicting = [ln.id for ln in already_there if kept.get(ln.id) != ln]
        await conn.execute("DELETE FROM fin_rejected_rows WHERE tenant = %s AND id = ANY(%s)", [tenant, [ln.id for ln in lines]])  # a row that now reads is no longer excluded
        for row_id, source, reason in rejected:
            await conn.execute(
                "INSERT INTO fin_rejected_rows (tenant, id, source, reason) VALUES (%s, %s, %s, %s) ON CONFLICT (tenant, id) DO UPDATE SET source = EXCLUDED.source, reason = EXCLUDED.reason",
                [tenant, row_id, source, reason],
            )
        recheck: list[int] = []
        if invoices_changed:
            cur = await conn.execute(
                "SELECT id FROM fin_pending_actions WHERE tenant = %s AND status = 'open' AND invoice_id = ANY(%s) ORDER BY id", [tenant, invoices_changed]
            )
            recheck = [int(row[0]) for row in await cur.fetchall()]
    return ImportResult(
        lines_added, len(already_there) - len(conflicting), tuple(conflicting), invoices_added, invoices_unchanged, tuple(invoices_changed), tuple(recheck)
    )


async def replace_ledger(
    tenant: str,
    vendors: Mapping[str, Sequence[str]],
    invoices: Sequence[Invoice],
    lines: Sequence[BankLine],
    rejected: Sequence[tuple[str, str, str]],
) -> None:
    """The tenant's whole ledger, replaced. Naturally idempotent: the delete and the inserts are one transaction, so a retry converges on the same rows. Refused, with nothing
    deleted, while an open action points at an invoice or a line the new ledger does not have: the check and the delete are one transaction, so no action can slip in between."""
    async with get_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM fin_pending_actions WHERE tenant = %s AND status = 'open' "
            "AND (NOT invoice_id = ANY(%s) OR (bank_line_id IS NOT NULL AND NOT bank_line_id = ANY(%s))) ORDER BY id",
            [tenant, [inv.id for inv in invoices], [ln.id for ln in lines]],
        )
        orphaned = [int(row[0]) for row in await cur.fetchall()]
        if orphaned:
            raise LedgerInUseError(f"open actions {', '.join(str(i) for i in orphaned)} point at rows the new ledger does not have; release them, or import instead of replacing")
        await conn.execute("DELETE FROM fin_vendor_names WHERE tenant = %s", [tenant])
        await conn.execute("DELETE FROM fin_invoices WHERE tenant = %s", [tenant])
        await conn.execute("DELETE FROM fin_bank_lines WHERE tenant = %s", [tenant])
        await conn.execute("DELETE FROM fin_rejected_rows WHERE tenant = %s", [tenant])
        for vendor, names in vendors.items():
            for name in names:
                await conn.execute("INSERT INTO fin_vendor_names (tenant, vendor, name) VALUES (%s, %s, %s)", [tenant, vendor, name])
        for inv in invoices:
            await conn.execute(
                "INSERT INTO fin_invoices (tenant, id, vendor, number, amount, currency, kind, issued, due) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [tenant, inv.id, inv.vendor, inv.number, inv.amount, inv.currency, inv.kind.value, inv.issued, inv.due],
            )
        for ln in lines:
            await conn.execute(
                "INSERT INTO fin_bank_lines (tenant, id, posted, amount, currency, memo, counterparty, direction, account) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [tenant, ln.id, ln.posted, ln.amount, ln.currency, ln.memo, ln.counterparty, ln.direction.value, ln.account],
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
