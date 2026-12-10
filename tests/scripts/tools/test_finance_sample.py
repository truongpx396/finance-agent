"""The seeded sample: every planted problem has its one right answer, and the matcher gets each of them.

The data is made by `scripts/tools/finance_sample.py`, so the answers are known, not judged. A perfect score here proves the rules still do what they were written to do
(a regression guard); it says nothing about a real bank's mess, which is what the pilot measures.
"""
from collections import Counter

from app.core.reconciliation import Outcome, find_duplicate_invoices
from scripts.tools.finance_sample import build, run, score


def test_every_planted_line_gets_its_known_answer():
    sample, _, decisions = run()
    wrong = {d.line_id: (d.outcome, d.invoice_ids, sample.truth[d.line_id]) for d in decisions if sample.truth[d.line_id] != (d.outcome, d.invoice_ids)}
    assert wrong == {}


def test_precision_and_recall_per_outcome():
    sample, _, decisions = run()
    report = score(decisions, sample.truth)
    assert {name: (r["precision"], r["recall"]) for name, r in report.items()} == {o.value: (1.0, 1.0) for o in Outcome}
    assert {name: r["lines"] for name, r in report.items()} == {"matched": 85, "partial": 1, "fee_netted": 2, "duplicate": 1, "unmatched": 5}


def test_a_wrong_invoice_does_not_count_as_a_hit():
    sample, _, decisions = run()
    first = next(d for d in decisions if d.outcome is Outcome.MATCHED)
    swapped = [d if d is not first else type(d)(d.line_id, d.outcome, ("ERP-X",), d.reason, d.needs_review) for d in decisions]
    assert score(swapped, sample.truth)["matched"]["precision"] < 1.0


def test_unreadable_rows_are_reported_and_leave_no_decision():
    sample, cleaned, decisions = run()
    assert [rid for c in cleaned for rid, _ in c.rejected] == ["B-BAD1", "B-BAD2"]
    assert {d.line_id for d in decisions}.isdisjoint({"B-BAD1", "B-BAD2"})
    assert sum(len(c.lines) for c in cleaned) == len(decisions) == 94


def test_most_lines_clear_without_a_person_and_the_rest_say_why():
    _, _, decisions = run()
    counts = Counter(d.needs_review for d in decisions)
    assert counts[False] / len(decisions) > 0.85
    assert all(d.reason for d in decisions)


def test_the_erp_double_entry_is_found_and_the_data_is_reproducible():
    assert len(find_duplicate_invoices(build().invoices)) == 1
    assert build().rows == build().rows
