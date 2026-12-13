"""The finance domain: the payment-control assistant (docs/FINANCE_CLOSE.md).

It reads a tenant's ledger and payment batches, every day, and tells a bookkeeper what is safe to pay, what the bank shows was paid, and what needs a person. The rules that match a line to an invoice are code (`app/domains/finance/rules/reconciliation.py`); the
model picks a tool, quotes what it returns and explains the exceptions. Its two writes (`hold_payment`, `release_hold`, `action_tools.py`) only record a decision a person approved;
it has no outward tool and no document search: `prefetch="never"` means no retrieval runs before the model, because every fact it may state is in a tool's result. Reuses `skill_search`/`use_skill` (`make_skill_tools("finance")`) and `ask_clarification`.
"""
from dataclasses import dataclass
from pathlib import Path

from langchain_core.tools import BaseTool

from app.agent.tools.builtin import (
    SHARED_TOOL_CAPABILITIES,
    ask_clarification,
    make_skill_tools,
    skill_tools_first,
)
from app.agent.tools.display import SHARED_TOOL_DISPLAY
from app.agent.tools.prompt_files import load_prompt
from app.core.security import Policy
from app.domains.finance.action_tools import ACTION_TOOL_CAPABILITIES, ACTION_TOOLS
from app.domains.finance.display import TOOL_DISPLAY as _FINANCE_TOOL_DISPLAY
from app.domains.finance.tools import FINANCE_POLICY
from app.domains.finance.tools import TOOL_CAPABILITIES as _FINANCE_TOOL_CAPABILITIES
from app.domains.finance.tools import TOOLS as _FINANCE_READS
from app.domains.shared.display import MAIL_DISPLAY
from app.ports.outbound.domains import AgentManifest, DomainPlugin, ToolDisplay

_SKILL_SEARCH, _USE_SKILL = make_skill_tools("finance")

_FINANCE_TOOLS = [*_FINANCE_READS, *ACTION_TOOLS]

_REUSED_READ_ONLY_TOOLS = [_SKILL_SEARCH, _USE_SKILL, ask_clarification]

_DISPLAY: dict[str, ToolDisplay] = {**SHARED_TOOL_DISPLAY, **MAIL_DISPLAY, **_FINANCE_TOOL_DISPLAY}

FINANCE_SYSTEM_PROMPT = load_prompt(Path(__file__).with_name("prompt.md"))


@dataclass
class _FinanceDomainPlugin:
    def tools(self) -> list[BaseTool]:
        return skill_tools_first(_FINANCE_TOOLS, _REUSED_READ_ONLY_TOOLS)

    def tool_capabilities(self) -> dict[str, str]:
        merged = {**_FINANCE_TOOL_CAPABILITIES, **ACTION_TOOL_CAPABILITIES}
        for name in ("skill_search", "use_skill", "ask_clarification"):
            merged[name] = SHARED_TOOL_CAPABILITIES[name]
        return merged

    def tool_display(self) -> dict[str, ToolDisplay]:
        return dict(_DISPLAY)

    def policy(self) -> Policy:
        return FINANCE_POLICY


FINANCE_DOMAIN_PLUGIN: DomainPlugin = _FinanceDomainPlugin()

FINANCE_MANIFEST = AgentManifest(
    name="finance",
    system_prompt=FINANCE_SYSTEM_PROMPT,
    allowed_tools=tuple(t.name for t in FINANCE_DOMAIN_PLUGIN.tools()),
    display_name="Finance / Payment control",
    description=(
        "Checks the tenant's payments every day: screens a payment batch before it goes to the bank (a held or already-paid invoice, an unknown payee, an account that is not the one last paid), "
        "holds an invoice whose vendor asked by email to be paid elsewhere, and reads the bank lines against the ERP's invoices: what matched, what was paid short or in parts (with the likely reason, as a hint), "
        "what was paid twice, and what no rule could place. Every figure and every verdict is computed by code and quoted from a tool. It can hold an invoice's payment or lift a hold, each only after a person approves; it cannot pay, post to the ERP or contact a vendor."
    ),
    icon="calculator",
    # Every fact it may state is in a tool's result, so nothing is retrieved before the model runs, and an answer is not followed by a second model call for follow-up chips.
    prefetch="never",
    # Money: a figure in an answer must be one a tool returned (pattern 180). The model quotes; the ledger's rules compute.
    numbers_from_tools=True,
    suggest_followups=False,
)
