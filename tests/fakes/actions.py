"""A fake for `ActionStore` (`app/domains/finance/ports.py`): refuses an insert under the same two keys the SQL's constraints do (`tool_call_id`, and `(tenant, idempotency_key)`),
and scopes every read by tenant."""
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from app.domains.finance.ports import PendingAction


class InMemoryActionStore:
    def __init__(self) -> None:
        self.rows: list[tuple[str, PendingAction, str, str]] = []  # (tenant, action, idempotency_key, tool_call_id): every row, whatever its status
        self.status: dict[int, str] = {}  # id -> open | released | done; absent is open
        self.released: dict[int, tuple[str, str]] = {}  # id -> (released_by, why)
        self.completed: dict[int, tuple[str, str]] = {}  # id -> (completed_by, ERP ref)

    async def record_action(
        self,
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
        evidence: str | None = None,
    ) -> tuple[int, bool]:
        for owner, action, key, call in self.rows:
            if (owner == tenant and key == idempotency_key) or call == tool_call_id:
                return action.id, False
        action = PendingAction(len(self.rows) + 1, kind, invoice_id, bank_line_id, reason, amount, currency, proposed_by, datetime.now(UTC), evidence)
        self.rows.append((tenant, action, idempotency_key, tool_call_id))
        return action.id, True

    async def open_actions(self, tenant: str, kind: str | None = None) -> list[PendingAction]:
        return [a for owner, a, _, _ in self.rows if owner == tenant and self.status.get(a.id, "open") == "open" and (kind is None or a.kind == kind)]

    async def release_holds(self, tenant: str, invoice_id: str, released_by: str, reason: str) -> list[int]:
        released = []
        for i, (owner, a, key, call) in enumerate(self.rows):
            if owner == tenant and a.kind == "hold_payment" and a.invoice_id == invoice_id and self.status.get(a.id, "open") == "open":
                self.status[a.id] = "released"
                self.released[a.id] = (released_by, reason)
                self.rows[i] = (owner, a, f"{key}#released-{a.id}", call)  # the key is free for the next hold, as in the SQL
                released.append(a.id)
        return sorted(released)

    async def holds_proposed_since(self, tenant: str, principal: str, since: datetime) -> int:
        return sum(1 for owner, a, _, _ in self.rows if owner == tenant and a.kind == "hold_payment" and a.proposed_by == principal and (a.created_at or since) >= since)

    async def complete_actions(self, tenant: str, ids: Sequence[int], completed_by: str, ref: str) -> list[int]:
        done = []
        for owner, a, _, _ in self.rows:
            if owner == tenant and a.kind == "post_match" and a.id in ids and self.status.get(a.id, "open") == "open":
                self.status[a.id] = "done"
                self.completed[a.id] = (completed_by, ref)
                done.append(a.id)
        return sorted(done)
