"""A finance ledger loaded with the seeded sample month, for the tests of the tools and the use cases."""
import pytest

from app.domains.finance.ports import action_store, ledger_store, payment_screen_store
from app.domains.finance.usecases import load_ledger
from app.ports.outbound.mail import mail_store
from scripts.tools.finance_load import load
from tests.fakes.actions import InMemoryActionStore
from tests.fakes.ledger import InMemoryLedgerStore
from tests.fakes.mail import InMemoryMailStore
from tests.fakes.payment_screen import InMemoryPaymentScreenStore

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


@pytest.fixture
def mailbox():
    """The team mailbox with one message the checks filed as vendor billing (`VB-1`) and one filed as a complaint (`CO-1`): what a bank-details hold may name, and what it may not."""
    fake = InMemoryMailStore()
    fake.seed("ecorp", "VB-1", category="vendor_billing", sender="billing@umbrella.example")
    fake.seed("ecorp", "CO-1", category="complaint")
    with mail_store.overriding(fake):
        yield fake


@pytest.fixture
def screen_store():
    fake = InMemoryPaymentScreenStore()
    with payment_screen_store.overriding(fake):
        yield fake

