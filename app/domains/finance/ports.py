"""The close assistant's system of record: vendors, ERP invoices, cleaned bank lines and the rows that could not be read, and the actions a person approved it to record.

Every method takes the tenant (the caller's `SecurityCtx`, never the model's) and the adapter scopes its statement by it. The agent only reads the ledger. Two things write it,
both the loader's (a script, later an ERP integration): `import_ledger` adds what is new and deletes nothing, so running it twice leaves the same rows (Principle IV), and
`replace_ledger` swaps a tenant's whole ledger, a development tool that refuses to orphan an open action. The agent's one write is `ActionStore.record_action`, below. The
Postgres adapter of both is `app/domains/finance/store.py`.
"""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from app.core.reconciliation import BankLine, Invoice
from app.ports.slot import Slot


@dataclass(frozen=True)
class ImportResult:
    """What one import did. It deletes nothing: a bank line already there is kept (a bank does not rewrite a posted line), an invoice already there is updated (the ERP owns it)."""

    lines_added: int
    lines_unchanged: int
    lines_conflicting: tuple[str, ...]  # same id, different content: kept as it was, reported so a person looks
    invoices_added: int
    invoices_unchanged: int
    invoices_changed: tuple[str, ...]  # same id, different content: updated to what the ERP now says
    actions_to_recheck: tuple[int, ...]  # open actions on an invoice that just changed: what they recorded may no longer be true


class LedgerInUseError(ValueError):
    """A replacement would delete a row an open action points at; the message names the actions."""


class LedgerStore(Protocol):
    async def vendor_names(self, tenant: str) -> dict[str, list[str]]: ...

    async def invoices(self, tenant: str) -> list[Invoice]: ...

    async def bank_lines(self, tenant: str, until: date) -> list[BankLine]:
        """Every line posted on or before `until`, oldest first: a payment's meaning depends on the ones before it (a second payment of an invoice is a duplicate)."""
        ...

    async def rejected_rows(self, tenant: str) -> list[tuple[str, str, str]]:
        """`(row id, source, why)` for each row the loader could not read."""
        ...

    async def import_ledger(
        self,
        tenant: str,
        vendors: Mapping[str, Sequence[str]],
        invoices: Sequence[Invoice],
        lines: Sequence[BankLine],
        rejected: Sequence[tuple[str, str, str]],
    ) -> ImportResult:
        """Adds what is new, deletes nothing, and is idempotent on the ids: a bank line is keyed by the bank's own id, an invoice by the ERP's."""
        ...

    async def replace_ledger(
        self,
        tenant: str,
        vendors: Mapping[str, Sequence[str]],
        invoices: Sequence[Invoice],
        lines: Sequence[BankLine],
        rejected: Sequence[tuple[str, str, str]],
    ) -> None:
        """The tenant's whole ledger, replaced. Raises `LedgerInUseError` (and changes nothing) when an open action points at an invoice or a line the new ledger lacks."""
        ...


ledger_store: Slot[LedgerStore] = Slot("ledger_store", LedgerStore)


@dataclass(frozen=True)
class PendingAction:
    id: int
    kind: str  # post_match | hold_payment
    invoice_id: str
    bank_line_id: str | None
    reason: str
    amount: Decimal
    currency: str
    proposed_by: str


class ActionStore(Protocol):
    """What a person approved the assistant to record, waiting for the system that carries it out (`fin_pending_actions`). The only writes this module's agent makes."""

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
        """`(id, created)`. Exactly once at the row: a repeated `tool_call_id` or `idempotency_key` inserts nothing and returns the row already there, `created` False."""
        ...

    async def open_actions(self, tenant: str, kind: str | None = None) -> list[PendingAction]: ...


action_store: Slot[ActionStore] = Slot("action_store", ActionStore)
