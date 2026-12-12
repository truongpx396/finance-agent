"""`make finance-export` (scripts/tools/finance_export.py): the files the payment run and the ERP read, and a person's word that the ERP took a journal. Building a file changes nothing."""
import dataclasses
from decimal import Decimal

import pytest

from app.domains.finance import usecases
from scripts.tools.finance_export import run


async def test_holds_come_out_as_a_file_with_only_the_open_ones(ledger, actions, mailbox):
    await usecases.hold_payment("ecorp", "controller", "ERP-115", "likely_duplicate", "call-1")

    out, err = await run("holds", "ecorp")

    assert out.splitlines()[0].startswith("invoice_id,") and out.splitlines()[1].startswith("ERP-115,") and err == ""


async def test_the_journal_exports_what_still_holds_and_lists_what_it_left_out_on_stderr(ledger, actions):
    await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")
    await usecases.post_match("ecorp", "controller", "ERP-102", "A0082", "call-2")
    changed = dataclasses.replace(next(i for i in await ledger.invoices("ecorp") if i.id == "ERP-20"), amount=Decimal("1.11"))
    await usecases.import_ledger("ecorp", {}, [changed], [], [])

    out, err = await run("journal", "ecorp")

    assert [line.split(",")[1] for line in out.splitlines()[1:]] == ["ERP-102"]
    assert err.startswith("left out action #1: the rules now place bank line A0018")


async def test_done_marks_the_matches_the_erp_took_and_says_what_it_left_alone(ledger, actions):
    await usecases.post_match("ecorp", "controller", "ERP-20", "A0018", "call-1")

    out, err = await run("done", "ecorp", [1, 9], "QBO-BATCH-7", " maya ")

    assert out == "ecorp: 1 match(es) done (1) under QBO-BATCH-7, by maya\n"
    assert err == "left alone (not an open match of this tenant): 9\n"


@pytest.mark.parametrize("missing", ["ids", "ref", "by"])
async def test_done_needs_the_ids_the_reference_and_a_name(ledger, actions, missing):
    args = {"ids": [1], "ref": "x", "by": "maya", missing: None}

    with pytest.raises(SystemExit, match="--ids, --ref and --by"):
        await run("done", "ecorp", args["ids"], args["ref"], args["by"])
