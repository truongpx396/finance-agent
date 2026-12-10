"""A fake for `ActionStore` (`app/domains/finance/ports.py`): refuses an insert under the same two keys the SQL's constraints do (`tool_call_id`, and `(tenant, idempotency_key)`),
and scopes every read by tenant."""
from decimal import Decimal

from app.domains.finance.ports import PendingAction


class InMemoryActionStore:
    def __init__(self) -> None:
        self.rows: list[tuple[str, PendingAction, str, str]] = []  # (tenant, action, idempotency_key, tool_call_id)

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
    ) -> tuple[int, bool]:
        for owner, action, key, call in self.rows:
            if (owner == tenant and key == idempotency_key) or call == tool_call_id:
                return action.id, False
        action = PendingAction(len(self.rows) + 1, kind, invoice_id, bank_line_id, reason, amount, currency, proposed_by)
        self.rows.append((tenant, action, idempotency_key, tool_call_id))
        return action.id, True

    async def open_actions(self, tenant: str, kind: str | None = None) -> list[PendingAction]:
        return [a for owner, a, _, _ in self.rows if owner == tenant and (kind is None or a.kind == kind)]
