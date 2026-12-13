"""A finance ledger loaded with the seeded sample month, for the tests of the tools and the use cases."""
from datetime import UTC, datetime

import pytest

from app.domains.finance import usecases
from app.domains.finance.ports import (
    action_store,
    callback_store,
    ledger_store,
    payment_run_store,
    payment_screen_store,
)
from app.domains.finance.usecases import load_ledger
from app.ports.outbound.mail import mail_store
from scripts.tools.finance_load import load
from tests.fakes.actions import InMemoryActionStore
from tests.fakes.callbacks import InMemoryCallbackStore
from tests.fakes.documents import InMemoryObjectStore
from tests.fakes.ledger import InMemoryLedgerStore
from tests.fakes.mail import InMemoryMailStore
from tests.fakes.payment_runs import InMemoryPaymentRunStore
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
def callbacks():
    fake = InMemoryCallbackStore()
    with callback_store.overriding(fake):
        yield fake


EMAIL_AT = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
FIRST_LOAD = datetime(2026, 9, 1, tzinfo=UTC)


@pytest.fixture
async def phoned(ledger, mailbox, callbacks):
    """What lets a callback count (docs/TOOL_PATTERNS.md 196): Umbrella's phone on file since the first load of vendors, and the vendor's email `VB-1` received on 2026-12-10."""
    mailbox.seed("ecorp", "VB-1", category="vendor_billing", sender="billing@umbrella.example", received_at=EMAIL_AT)
    await callbacks.import_contacts("ecorp", {"umbrella": [("phone", "5550100")]}, FIRST_LOAD)
    return callbacks


async def confirm_by_phone(by: str = "maya", mail: str = "VB-1", phone: str = "555-0100", *, confirmed: bool = True, call: str = "tc-callback"):
    """A person's recorded phone call, through the use case (the tool is a thin wrapper over it)."""
    return await usecases.record_callback("ecorp", by, mail, phone, "the vendor said so", call, confirmed=confirmed)


@pytest.fixture
def runs():
    fake = InMemoryPaymentRunStore()
    with payment_run_store.overriding(fake):
        yield fake


@pytest.fixture
def outbox():
    """The object store the bank file is put in, in memory."""
    from app.ports.outbound import storage

    fake = InMemoryObjectStore()
    with storage.object_store.overriding(fake):
        yield fake


@pytest.fixture
def screen_store():
    fake = InMemoryPaymentScreenStore()
    with payment_screen_store.overriding(fake):
        yield fake

