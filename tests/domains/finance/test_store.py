"""app/domains/finance/store.py's statements: the tenant is in every one, and a replace is one transaction. Statement shape only (no live Postgres): it proves the SQL
text and parameters, not the table's constraints."""
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal

from app.core.reconciliation import BankLine, Invoice
from app.domains.finance import store


class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    async def fetchall(self):
        return self._rows


class _Connection:
    def __init__(self, rows=()):
        self.statements: list[tuple[str, list]] = []
        self._rows = list(rows)

    async def execute(self, sql, params):
        self.statements.append((sql, list(params)))
        return _Cursor(self._rows)


def _bind(monkeypatch, conn):
    @asynccontextmanager
    async def get_connection():
        yield conn

    monkeypatch.setattr(store, "get_connection", get_connection)


async def test_every_read_names_the_tenant(monkeypatch):
    conn = _Connection()
    _bind(monkeypatch, conn)

    await store.vendor_names("ecorp")
    await store.invoices("ecorp")
    await store.bank_lines("ecorp", date(2026, 11, 30))
    await store.rejected_rows("ecorp")

    assert all("tenant = %s" in sql and params[0] == "ecorp" for sql, params in conn.statements)
    assert conn.statements[2][1] == ["ecorp", date(2026, 11, 30)]
    assert "posted <= %s" in conn.statements[2][0]


async def test_amounts_come_back_as_decimals_never_floats(monkeypatch):
    _bind(monkeypatch, _Connection([("L1", date(2026, 11, 2), "1873.40", "USD", "m", "ACME")]))

    [line] = await store.bank_lines("ecorp", date(2026, 11, 30))

    assert line.amount == Decimal("1873.40")
    assert isinstance(line.amount, Decimal)


async def test_replace_ledger_deletes_then_inserts_every_row_for_the_one_tenant(monkeypatch):
    conn = _Connection()
    _bind(monkeypatch, conn)
    invoices = [Invoice("ERP-1", "acme", "INV-0001", Decimal("100.00"), "USD")]
    lines = [BankLine("L1", date(2026, 11, 2), Decimal("100.00"), "USD", "INV-0001", "ACME CORP")]

    await store.replace_ledger("ecorp", {"acme": ["Acme Corp", "ACME CORP SG"]}, invoices, lines, [("B1", "bank_b", "amount is missing")])

    kinds = [sql.split()[0] for sql, _ in conn.statements]
    assert kinds == ["DELETE"] * 4 + ["INSERT"] * 5
    assert all(params[0] == "ecorp" for _, params in conn.statements)
    assert all("%s" in sql and "ecorp" not in sql for sql, _ in conn.statements)  # parameters, never values in the text
