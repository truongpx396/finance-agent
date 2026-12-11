"""A finance ledger loaded with the seeded sample month, for the tests of the tools and the use cases."""
import pytest

from app.domains.finance.ports import action_store, ledger_store
from app.domains.finance.usecases import load_ledger
from scripts.tools.finance_load import load
from tests.fakes.actions import InMemoryActionStore
from tests.fakes.ledger import InMemoryLedgerStore

CONFIG = {"configurable": {"ctx": {"tenant": "ecorp", "principal": "controller", "claims": {}}}}
NOVEMBER = {"start": "2026-11-01", "end": "2026-11-30"}


@pytest.fixture
async def ledger():
    fake = InMemoryLedgerStore()
    with ledger_store.overriding(fake):
        await load("ecorp")
        yield fake


@pytest.fixture
def load_rows():
    return load_ledger


@pytest.fixture
def actions():
    fake = InMemoryActionStore()
    with action_store.overriding(fake):
        yield fake
