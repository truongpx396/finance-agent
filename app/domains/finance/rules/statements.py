"""The pure half of a statement import and of a month's sign-off: standard library and `reconciliation.py` only, so the same decision runs in the store, a job and a test.

A statement is a bank's own claim: this account, this currency, these days, opened at X and closed at Y. The lines imported with it must explain the difference exactly, or a line is
missing, doubled or wrong, and a month reconciled on top of it is reconciled on sand. `statement_refusal` says why a file does not add up, in a sentence a person can act on.

A month is `open`, `reconciled` (someone signed it off; it can be reopened) or `locked` (final). The state is a fact about the books, not about the model: the assistant never changes it.
"""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise

from app.domains.finance.rules.reconciliation import BankLine, Direction


@dataclass(frozen=True)
class Statement:
    account: str
    currency: str
    start: date  # the first day it covers
    end: date  # the last day it covers
    opening: Decimal  # the balance the bank says the account opened with (negative: overdrawn)
    closing: Decimal


class PeriodState(StrEnum):
    OPEN = "open"
    RECONCILED = "reconciled"
    LOCKED = "locked"


_STEPS = {(PeriodState.OPEN, PeriodState.RECONCILED), (PeriodState.RECONCILED, PeriodState.OPEN), (PeriodState.RECONCILED, PeriodState.LOCKED)}


def period_of(day: date) -> str:
    """The calendar month a day belongs to, as `YYYY-MM`: the unit a month-end close signs off."""
    return f"{day.year:04d}-{day.month:02d}"


def months_between(first: date, last: date) -> list[str]:
    months, year, month = [], first.year, first.month
    while (year, month) <= (last.year, last.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def movement(lines: Sequence[BankLine]) -> Decimal:
    """What the lines did to the balance: money in adds, money out takes away."""
    return sum((ln.amount if ln.direction is Direction.IN else -ln.amount for ln in lines), Decimal(0))


def statement_refusal(statement: Statement, lines: Sequence[BankLine], unreadable: int = 0) -> str | None:
    """None when the statement adds up; else why it does not. Nothing here is repaired: a file that does not foot is sent back, not corrected."""
    if statement.end < statement.start:
        return f"the statement ends ({statement.end}) before it starts ({statement.start})"
    if unreadable:
        return f"{unreadable} row(s) could not be read, so the statement cannot be checked against its balances: fix them and import it again"
    for ln in lines:
        if ln.account != statement.account:
            return f"line {ln.id} is on account {ln.account!r}, not the statement's {statement.account!r}"
        if ln.currency != statement.currency:
            return f"line {ln.id} is in {ln.currency}, not the statement's {statement.currency}"
        if not statement.start <= ln.posted <= statement.end:
            return f"line {ln.id} is dated {ln.posted}, outside the statement's {statement.start} to {statement.end}"
    moved = movement(lines)
    explained = statement.opening + moved
    if explained != statement.closing:
        gap = statement.closing - explained
        return (
            f"opening {statement.opening} plus the lines' movement {moved} is {explained}, but the statement closes at {statement.closing}: "
            f"{abs(gap)} {'more' if gap > 0 else 'less'} than the lines explain, so a line is missing or wrong"
        )
    return None


def chain_gaps(statements: Sequence[Statement]) -> list[str]:
    """Where one account's statements do not join: a statement must open with the balance the one before it closed with. A gap means a whole statement is missing (or one was restated),
    which no single statement's own check can see. Said, not refused: a first statement has nothing before it, and a person decides what a gap is."""
    gaps: list[str] = []
    ordered = sorted(statements, key=lambda s: (s.account, s.currency, s.end))
    for before, after in pairwise(ordered):
        if (before.account, before.currency) == (after.account, after.currency) and after.opening != before.closing:
            gaps.append(
                f"account {after.account!r} ({after.currency}): the statement ending {before.end} closes at {before.closing} but the next one, ending {after.end}, opens at "
                f"{after.opening}: a statement between them is missing, or one was restated"
            )
    return gaps


def transition_refusal(current: PeriodState, target: PeriodState) -> str | None:
    """None when the month may go from `current` to `target`; else why not. The same state again is not a change."""
    if current is target:
        return None
    if current is PeriodState.LOCKED:
        return "a locked month is final: only a database administrator changes it"
    if (current, target) not in _STEPS:
        return f"a month goes open, reconciled, locked, one step at a time (and back from reconciled to open); {current.value} to {target.value} is not a step"
    return None


def month_bounds(month: str) -> tuple[date, date]:
    """The first and last day of a `YYYY-MM` month."""
    year, number = int(month[:4]), int(month[5:7])
    following = date(year + 1, 1, 1) if number == 12 else date(year, number + 1, 1)
    return date(year, number, 1), following - timedelta(days=1)


def oldest_open_month(first: date, last: date, signed_off: Mapping[str, str]) -> str | None:
    """The close period when nobody names one: the oldest month that has bank lines (the days `first` to `last`) and has not been signed off, because a close runs oldest first. None when
    every one of them is signed off."""
    return next((month for month in months_between(first, last) if month not in signed_off), None)
