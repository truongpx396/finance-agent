"""The statement check and the month's steps: pure, no store, no clock."""
from datetime import date
from decimal import Decimal

import pytest

from app.domains.finance.rules.reconciliation import BankLine, Direction
from app.domains.finance.rules.statements import (
    PeriodState,
    Statement,
    month_bounds,
    months_between,
    movement,
    oldest_open_month,
    period_of,
    statement_refusal,
    transition_refusal,
)


def ln(n: int, amount: str, direction: Direction = Direction.OUT, day: int = 5, account: str = "main", currency: str = "USD") -> BankLine:
    return BankLine(f"L{n}", date(2026, 11, day), Decimal(amount), currency, "m", "c", direction, account)


def stmt(opening: str, closing: str, **kw) -> Statement:
    return Statement(kw.get("account", "main"), kw.get("currency", "USD"), date(2026, 11, 1), date(2026, 11, 30), Decimal(opening), Decimal(closing))


def test_a_statement_whose_lines_explain_the_difference_exactly_is_accepted():
    lines = [ln(1, "100.00"), ln(2, "50.25", Direction.IN), ln(3, "0.10"), ln(4, "0.20")]
    assert movement(lines) == Decimal("-50.05")  # 100.00 and 0.10 and 0.20 out, 50.25 in
    assert statement_refusal(stmt("1000.00", "949.95"), lines) is None  # to the cent: no float in sight


def test_a_missing_line_is_named_by_how_far_off_the_total_is_and_which_way():
    lines = [ln(1, "100.00")]
    short = statement_refusal(stmt("1000.00", "850.00"), lines)  # 50.00 went out that no line explains
    assert short is not None and "50.00 less than the lines explain" in short and "missing or wrong" in short
    extra = statement_refusal(stmt("1000.00", "950.00"), lines)  # 50.00 came in that no line explains
    assert extra is not None and "50.00 more than the lines explain" in extra


def test_a_row_that_could_not_be_read_means_the_statement_cannot_be_checked_at_all():
    reason = statement_refusal(stmt("1000.00", "900.00"), [ln(1, "100.00")], unreadable=2)
    assert reason is not None and "2 row(s) could not be read" in reason


@pytest.mark.parametrize(
    ("line", "says"),
    [
        (ln(1, "1.00", account="ops-usd"), "is on account 'ops-usd', not the statement's 'main'"),
        (ln(1, "1.00", currency="EUR"), "is in EUR, not the statement's USD"),
        (ln(1, "1.00", day=1).__class__("L9", date(2026, 12, 2), Decimal("1.00"), "USD", "m", "c"), "outside the statement's 2026-11-01 to 2026-11-30"),
    ],
)
def test_a_line_that_belongs_to_another_account_currency_or_month_is_refused(line, says):
    reason = statement_refusal(stmt("10.00", "9.00"), [line])
    assert reason is not None and says in reason


def test_a_statement_that_ends_before_it_starts_is_refused():
    backwards = Statement("main", "USD", date(2026, 11, 30), date(2026, 11, 1), Decimal(0), Decimal(0))
    reason = statement_refusal(backwards, [])
    assert reason is not None and "ends (2026-11-01) before it starts" in reason


def test_an_overdrawn_account_and_an_empty_month_both_foot():
    assert statement_refusal(stmt("-20.00", "-120.00"), [ln(1, "100.00")]) is None
    assert statement_refusal(stmt("500.00", "500.00"), []) is None


def test_a_day_belongs_to_one_month_and_a_range_names_each_month_it_touches():
    assert period_of(date(2026, 11, 30)) == "2026-11"
    assert months_between(date(2026, 11, 20), date(2027, 2, 3)) == ["2026-11", "2026-12", "2027-01", "2027-02"]
    assert months_between(date(2026, 11, 1), date(2026, 11, 30)) == ["2026-11"]


@pytest.mark.parametrize(
    ("current", "target", "ok"),
    [
        (PeriodState.OPEN, PeriodState.RECONCILED, True),
        (PeriodState.RECONCILED, PeriodState.OPEN, True),  # a person reopens a month they signed off
        (PeriodState.RECONCILED, PeriodState.LOCKED, True),
        (PeriodState.OPEN, PeriodState.LOCKED, False),  # locking is the step after someone has signed off
        (PeriodState.LOCKED, PeriodState.OPEN, False),
        (PeriodState.LOCKED, PeriodState.RECONCILED, False),
        (PeriodState.OPEN, PeriodState.OPEN, True),  # the state it is already in is not a change
        (PeriodState.LOCKED, PeriodState.LOCKED, True),
    ],
)
def test_a_month_takes_one_step_at_a_time_and_a_locked_month_takes_none(current, target, ok):
    assert (transition_refusal(current, target) is None) is ok


@pytest.mark.parametrize(
    ("month", "first", "last"),
    [("2026-11", date(2026, 11, 1), date(2026, 11, 30)), ("2026-12", date(2026, 12, 1), date(2026, 12, 31)), ("2028-02", date(2028, 2, 1), date(2028, 2, 29)), ("2026-02", date(2026, 2, 1), date(2026, 2, 28))],
)
def test_a_month_runs_from_its_first_day_to_its_last_including_december_and_leap_years(month, first, last):
    assert month_bounds(month) == (first, last)


def test_the_close_period_is_the_oldest_month_with_lines_nobody_signed_off():
    signed = {"2026-09": "locked", "2026-10": "reconciled"}

    assert oldest_open_month(date(2026, 9, 15), date(2026, 12, 2), signed) == "2026-11"
    assert oldest_open_month(date(2026, 9, 15), date(2026, 12, 2), {}) == "2026-09"
    assert oldest_open_month(date(2026, 9, 15), date(2026, 10, 2), signed) is None, "every month with lines is signed off: there is no open period"
    assert oldest_open_month(date(2026, 9, 15), date(2026, 9, 15), {"2026-08": "locked"}) == "2026-09", "a signed-off month before the first line is nothing to the answer"
