"""The finance domain: the month-end close assistant (docs/FINANCE_CLOSE.md).

It reads a tenant's ledger and tells an accountant where a bank reconciliation stands. The rules that match a line to an invoice are code (`app/core/reconciliation.py`); the
model picks a tool, quotes what it returns and explains the exceptions. It has no write tool, no outward tool and no document search: `prefetch="never"` means no retrieval runs
before the model, because every fact it may state is in a tool's result. Reuses `skill_search`/`use_skill` (`make_skill_tools("finance")`) and `ask_clarification`.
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
from app.domains.finance.display import TOOL_DISPLAY as _FINANCE_TOOL_DISPLAY
from app.domains.finance.tools import FINANCE_POLICY
from app.domains.finance.tools import TOOL_CAPABILITIES as _FINANCE_TOOL_CAPABILITIES
from app.domains.finance.tools import TOOLS as _FINANCE_TOOLS
from app.ports.outbound.domains import AgentManifest, DomainPlugin, ToolDisplay

_SKILL_SEARCH, _USE_SKILL = make_skill_tools("finance")

_REUSED_READ_ONLY_TOOLS = [_SKILL_SEARCH, _USE_SKILL, ask_clarification]

_DISPLAY: dict[str, ToolDisplay] = {**SHARED_TOOL_DISPLAY, **_FINANCE_TOOL_DISPLAY}

FINANCE_SYSTEM_PROMPT = load_prompt(Path(__file__).with_name("prompt.md"))


@dataclass
class _FinanceDomainPlugin:
    def tools(self) -> list[BaseTool]:
        return skill_tools_first(_FINANCE_TOOLS, _REUSED_READ_ONLY_TOOLS)

    def tool_capabilities(self) -> dict[str, str]:
        merged = dict(_FINANCE_TOOL_CAPABILITIES)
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
    display_name="Finance / Close assistant",
    description=(
        "Reads the tenant's bank lines and ERP invoices and tells an accountant where a month-end reconciliation stands: what matched, what is a part-payment or a fee netted off, "
        "what was paid twice, and what no rule could place. Every figure is computed by code and quoted from a tool; it cannot post or change anything."
    ),
    icon="calculator",
    # Every fact it may state is in a tool's result, so nothing is retrieved before the model runs, and an answer is not followed by a second model call for follow-up chips.
    prefetch="never",
    # Money: a figure in an answer must be one a tool returned (pattern 180). The model quotes; the ledger's rules compute.
    numbers_from_tools=True,
    suggest_followups=False,
)
