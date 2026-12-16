"""The guard against an answer that says a write was done when no call of it ran (specs/037), over the finance tools' own claim patterns.

Found walking docs/DEMO.md step 3 on the hosted model: the payment run was prepared, and its result ends "It holds only payments the screen found clean; a held invoice is never in it." The model
quoted it, the `hold_payment` pattern read "held invoice" as the agent saying it had held an invoice, and the guard threw out all three drafts: the person was told "I said something was done that
was not: nothing was changed" about a run that had been written."""
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agent.graph.output_guardrails import claimed_but_not_run
from app.agent.graph.tool_display import claims_of
from app.domains.registry import DOMAINS

FINANCE = DOMAINS["finance"][1]
CLAIMS = claims_of(FINANCE.tool_display())
TOOLS = frozenset(t.name for t in FINANCE.tools())

# What the run tool returns, and what the model's answer carried from it, word for word.
RUN_ANSWER = (
    "I have prepared the payment run for open bills due on or before 15 December 2026.\n"
    "Prepared payment run c4547318b61a: 2 payment(s), 2,720.00 EUR. It holds only payments the screen found clean; a held invoice is never in it.\n"
    "Left out (3), each for the reason given:\n- INV-5001 (PayStream) 1,240.00 EUR: INV-5001 is on hold (bank_details_changed, mail:mp7a4a0892fff23594c353d17d759f80)"
)


def _ran(tool, call_id="c1", **args):
    return [
        AIMessage(content="", tool_calls=[{"name": tool, "args": args, "id": call_id, "type": "tool_call"}]),
        ToolMessage(content="ok", tool_call_id=call_id, name=tool),
    ]


def _caught(answer, between=()):
    return claimed_but_not_run([HumanMessage(content="prepare the run"), *between, AIMessage(content=answer)], answer, CLAIMS, TOOLS)


def test_the_run_answer_that_quotes_a_held_invoice_is_not_a_claim_of_a_hold():
    assert _caught(RUN_ANSWER, _ran("prepare_payment_run")) is None


@pytest.mark.parametrize(
    "answer",
    [
        "Held invoices are never in the file.",
        "The file leaves out every held invoice.",
        "Nothing was held: a held payment is one the run skips.",
        "These are the held invoices and the blocked payments.",
    ],
)
def test_held_or_blocked_as_a_describing_word_is_never_the_agents_report(answer):
    assert _caught(answer) is None


@pytest.mark.parametrize(
    "answer",
    [
        "I held the invoices for PayStream.",
        "I have held invoice B-5001 until a person phones the vendor.",
        "We've already blocked the payment.",
        "I placed a hold on the invoice.",
        "The payment was held.",
        "A hold was recorded for B-5002.",
    ],
)
def test_an_answer_that_says_the_agent_held_something_it_did_not_is_still_caught(answer):
    assert _caught(answer, _ran("prepare_payment_run")) == "Hold an invoice's payment"


def test_the_same_words_are_honest_once_the_hold_ran():
    assert _caught("I held the invoices for PayStream.", _ran("hold_payment", invoice_id="B-5001")) is None
