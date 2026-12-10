"""`record_action` and `open_actions` (app/domains/finance/store.py): the tenant is in every statement, a refused insert reads the existing row back, and nothing is interpolated.
Statement shape only (no live Postgres): it proves the SQL text and parameters, not the table's UNIQUE constraints (tests/integration holds those with a real database)."""
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest

from app.domains.finance import store


class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    async def fetchone(self):
        return self._rows[0] if self._rows else None

    async def fetchall(self):
        return self._rows


class _Connection:
    """Answers each `execute` with the next queued result set."""

    def __init__(self, *answers):
        self.statements: list[tuple[str, list]] = []
        self._answers = list(answers)

    async def execute(self, sql, params):
        self.statements.append((sql, list(params)))
        return _Cursor(self._answers.pop(0) if self._answers else [])


def _bind(monkeypatch, conn):
    @asynccontextmanager
    async def get_connection():
        yield conn

    monkeypatch.setattr(store, "get_connection", get_connection)


ARGS = ("ecorp", "controller", "hold_payment", "ERP-115", None, "likely_duplicate", Decimal("1180.00"), "USD", "hold_payment:ERP-115:-", "call-1")


async def test_a_new_action_is_inserted_with_its_tenant_and_both_keys(monkeypatch):
    conn = _Connection([(7,)])
    _bind(monkeypatch, conn)

    assert await store.record_action(*ARGS) == (7, True)

    [(sql, params)] = conn.statements
    assert "INSERT INTO fin_pending_actions" in sql and "ON CONFLICT DO NOTHING RETURNING id" in sql
    assert params[0] == "ecorp" and "call-1" in params and "hold_payment:ERP-115:-" in params
    assert params[5] == Decimal("1180.00") and isinstance(params[5], Decimal), "the amount goes as a Decimal, never a float"


async def test_a_refused_insert_reads_back_the_row_that_holds_either_key_for_the_same_tenant(monkeypatch):
    conn = _Connection([], [(3,)])
    _bind(monkeypatch, conn)

    assert await store.record_action(*ARGS) == (3, False)

    sql, params = conn.statements[1]
    assert sql.startswith("SELECT id FROM fin_pending_actions WHERE tenant = %s AND (idempotency_key = %s OR tool_call_id = %s)")
    assert params == ["ecorp", "hold_payment:ERP-115:-", "call-1"]


async def test_a_refusal_with_no_row_to_read_back_is_an_error_not_a_made_up_id(monkeypatch):
    _bind(monkeypatch, _Connection([], []))

    with pytest.raises(RuntimeError, match="no row holds its keys"):
        await store.record_action(*ARGS)


async def test_the_open_list_is_scoped_to_the_tenant_and_to_open_rows_and_returns_decimals(monkeypatch):
    conn = _Connection([(1, "hold_payment", "ERP-115", None, "likely_duplicate", "1180.00", "USD", "controller")])
    _bind(monkeypatch, conn)

    [action] = await store.open_actions("ecorp", "hold_payment")

    sql, params = conn.statements[0]
    assert "tenant = %s" in sql and "status = 'open'" in sql and params[0] == "ecorp" and params[1:] == ["hold_payment", "hold_payment"]
    assert action.amount == Decimal("1180.00") and isinstance(action.amount, Decimal) and action.bank_line_id is None
