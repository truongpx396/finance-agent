"""`make finance-period`: a month's sign-off is an operator's act, with a name, and never the agent's."""
import pytest

from app.domains.finance.ports import PeriodStateError, ledger_store
from scripts.tools.finance_period import run
from tests.fakes.ledger import InMemoryLedgerStore


@pytest.fixture
def store():
    fake = InMemoryLedgerStore()
    with ledger_store.overriding(fake):
        yield fake


async def test_it_signs_a_month_off_with_a_name_and_lists_it(store):
    assert await run("ecorp", None, None, None) == "ecorp: every month is open"

    assert await run("ecorp", "2026-11", "reconciled", " maya ") == "ecorp 2026-11: reconciled (by maya)"

    assert await run("ecorp", None, None, None) == "2026-11: reconciled"


async def test_a_change_needs_a_state_and_a_name(store):
    with pytest.raises(SystemExit, match="--state and --by"):
        await run("ecorp", "2026-11", "reconciled", None)


async def test_a_step_the_month_cannot_take_is_refused_with_the_reason(store):
    with pytest.raises(PeriodStateError, match="one step at a time"):
        await run("ecorp", "2026-11", "locked", "maya")


def test_the_agent_has_no_tool_that_changes_a_months_state():
    from app.domains.finance.action_tools import ACTION_TOOLS
    from app.domains.finance.tools import TOOLS

    assert not any("period" in t.name or "state" in t.name or "sign" in t.name for t in [*TOOLS, *ACTION_TOOLS])
