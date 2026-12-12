"""What leaves the finance module as a file: the open holds the payment run reads, and the recorded matches an ERP imports as a journal (docs/FINANCE_CLOSE.md).

Standard library and `app/core/reconciliation.py` only. A file is a read of what a person already approved: building it changes nothing, and what the ERP did with it is told back by a
person (`usecases.complete_matches`), never assumed. Every text cell passes `safe_cell`: a vendor name is typed into an ERP by someone else, and a cell that begins with `=`, `+`, `-` or `@`
is a formula to a spreadsheet that opens the file (CSV injection), so it is written as text.
"""
import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.core.reconciliation import CURRENCY_EXPONENT

HOLDS_HEADER = ("invoice_id", "invoice_number", "vendor", "amount", "currency", "reason", "evidence", "proposed_by", "action_id", "held_since")
JOURNAL_HEADER = (
    "action_id",
    "invoice_id",
    "invoice_number",
    "vendor",
    "bank_line_id",
    "bank_posted",
    "bank_account",
    "paid_amount",
    "invoice_amount",
    "difference",
    "currency",
    "rule",
    "proposed_by",
    "recorded_at",
)
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(text: str) -> str:
    """Text a spreadsheet will not run: a leading apostrophe, the way Excel and Sheets themselves write a literal."""
    return "'" + text if text.startswith(_FORMULA_STARTS) else text


def amount_text(amount: Decimal, currency: str) -> str:
    """The amount in the currency's own decimals and no thousands separator, so an importer reads it without guessing."""
    return f"{amount:.{CURRENCY_EXPONENT.get(currency, 2)}f}"


@dataclass(frozen=True)
class HoldRow:
    action_id: int
    invoice_id: str
    invoice_number: str  # "" when the invoice is no longer in the ledger
    vendor: str
    amount: Decimal  # still owed when the hold was recorded
    currency: str
    reason: str
    evidence: str | None
    proposed_by: str
    held_since: datetime | None


@dataclass(frozen=True)
class JournalRow:
    action_id: int  # the ERP-side key: an importer that has seen it skips the row, so a file imported twice posts once
    invoice_id: str
    invoice_number: str
    vendor: str
    bank_line_id: str
    bank_posted: date
    bank_account: str
    paid: Decimal
    invoice_amount: Decimal
    currency: str
    rule: str  # matched | fee_netted
    proposed_by: str
    recorded_at: datetime | None

    @property
    def difference(self) -> Decimal:
        """Invoice minus paid: what a fee netted off took, positive when the bank paid less."""
        return self.invoice_amount - self.paid


def _csv(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def _stamp(at: datetime | None) -> str:
    return at.isoformat(timespec="seconds") if at is not None else ""


def holds_csv(rows: Sequence[HoldRow]) -> str:
    return _csv(
        HOLDS_HEADER,
        [
            [
                safe_cell(r.invoice_id),
                safe_cell(r.invoice_number),
                safe_cell(r.vendor),
                amount_text(r.amount, r.currency),
                r.currency,
                r.reason,
                safe_cell(r.evidence or ""),
                safe_cell(r.proposed_by),
                str(r.action_id),
                _stamp(r.held_since),
            ]
            for r in rows
        ],
    )


def journal_csv(rows: Sequence[JournalRow]) -> str:
    return _csv(
        JOURNAL_HEADER,
        [
            [
                str(r.action_id),
                safe_cell(r.invoice_id),
                safe_cell(r.invoice_number),
                safe_cell(r.vendor),
                safe_cell(r.bank_line_id),
                r.bank_posted.isoformat(),
                safe_cell(r.bank_account),
                amount_text(r.paid, r.currency),
                amount_text(r.invoice_amount, r.currency),
                amount_text(r.difference, r.currency),
                r.currency,
                r.rule,
                safe_cell(r.proposed_by),
                _stamp(r.recorded_at),
            ]
            for r in rows
        ],
    )
