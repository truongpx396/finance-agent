"""Tracing the bank's money-out lines back to the payment runs a person approved (docs/TOOL_PATTERNS.md 199). Standard library only.

A control is only a control if what left the bank can be shown to have come through it. Each payment a run wrote carries a reference (`RunLine.end_to_end_id`, also written into the payment's remittance
text, which is what a statement keeps). This reads a period's money-out lines and says, for each, whether a run asked for it:

- **traced**: the line carries a run's reference and the amount and currency are the run's (or, for a bank that drops the reference, the amount, currency and vendor match one run payment that is due);
- **different**: it carries a run's reference but another amount or currency: the bank paid something the run did not ask for;
- **twice**: a run's reference again, after one line already used it;
- **outside**: money out to a vendor that no run asked for. That is the line this exists to find;
- **unseen**: a run payment whose day has passed by more than the grace with nothing on the bank: not paid, refused by the signatory, or paid under another name.

Money out to someone who is not a vendor (payroll, tax, the bank's own fee) is counted and not judged: nothing here knows what it should have been. No store, no clock and no model.
"""
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.domains.finance.rules.payment_run import RunLine
from app.domains.finance.rules.reconciliation import (
    BankLine,
    Direction,
    VendorDirectory,
)

REFERENCE = re.compile(r"\b[0-9a-f]{12}-\d{3}\b")
UNSEEN_GRACE = timedelta(days=3)  # a payment executes the day asked and shows on a statement within a day or two
FALLBACK_WINDOW = (timedelta(days=1), timedelta(days=7))  # a payment with no reference is matched only if it posted from a day before to a week after the run's day


@dataclass(frozen=True)
class RunPayment:
    """One payment of one run, with the day the run asked the bank to execute it."""

    run_id: str
    execute_on: date
    line: RunLine


@dataclass(frozen=True)
class Traced:
    bank: BankLine
    payment: RunPayment
    how: str  # `reference` or `amount and payee`


@dataclass(frozen=True)
class Trace:
    traced: list[Traced] = field(default_factory=list)
    different: list[Traced] = field(default_factory=list)
    twice: list[Traced] = field(default_factory=list)
    outside: list[BankLine] = field(default_factory=list)
    unseen: list[RunPayment] = field(default_factory=list)
    other_out: int = 0  # money out to someone who is not a vendor: counted, not judged

    @property
    def problems(self) -> int:
        return len(self.different) + len(self.twice) + len(self.outside)


def trace(lines: Sequence[BankLine], payments: Sequence[RunPayment], vendors: VendorDirectory, as_of: date) -> Trace:
    """`lines` are the period's bank lines (money in is ignored), `payments` every payment of every run that could fall in it, `as_of` the latest day the bank has told us about (not the wall clock: a
    statement that stops on the 10th says nothing about the 12th)."""
    by_ref = {p.line.end_to_end_id: p for p in payments}
    used: set[str] = set()
    result = Trace()
    other_out = 0
    for line in sorted((ln for ln in lines if ln.direction is Direction.OUT), key=lambda ln: (ln.posted, ln.id)):
        ref = next((r for r in REFERENCE.findall(line.memo) if r in by_ref), None)
        if ref is not None:
            payment = by_ref[ref]
            hit = Traced(line, payment, "reference")
            if ref in used:
                result.twice.append(hit)
            elif (line.amount, line.currency) != (payment.line.amount, payment.line.currency):
                used.add(ref)
                result.different.append(hit)
            else:
                used.add(ref)
                result.traced.append(hit)
            continue
        resolved = vendors.resolve(line.counterparty)
        vendor = resolved[0] if resolved else None
        if vendor is None:
            other_out += 1
            continue
        due = next(
            (
                p
                for p in sorted(payments, key=lambda p: (p.execute_on, p.line.n))
                if p.line.end_to_end_id not in used
                and p.line.vendor == vendor
                and (p.line.amount, p.line.currency) == (line.amount, line.currency)
                and p.execute_on - FALLBACK_WINDOW[0] <= line.posted <= p.execute_on + FALLBACK_WINDOW[1]
            ),
            None,
        )
        if due is None:
            result.outside.append(line)
        else:
            used.add(due.line.end_to_end_id)
            result.traced.append(Traced(line, due, "amount and payee"))
    unseen = [p for p in sorted(payments, key=lambda p: (p.execute_on, p.run_id, p.line.n)) if p.line.end_to_end_id not in used and p.execute_on + UNSEEN_GRACE < as_of]
    return Trace(result.traced, result.different, result.twice, result.outside, unseen, other_out)
