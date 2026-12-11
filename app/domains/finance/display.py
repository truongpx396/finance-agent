"""How a person is told about the finance domain's tools (`ToolDisplay`, specs/025). All four only read, so none has an approval card to describe."""
from collections.abc import Mapping
from typing import Any

from app.agent.tools.display import about
from app.ports.outbound.domains import ToolDisplay


def _period(args: Mapping[str, Any]) -> str | None:
    return f"{args['start']} to {args['end']}" if args.get("start") and args.get("end") else None


TOOL_DISPLAY: dict[str, ToolDisplay] = {
    "reconciliation_summary": ToolDisplay("Summarise a period's reconciliation", subject=_period),
    "list_exceptions": ToolDisplay("List the lines a person should look at", subject=_period),
    "find_duplicate_payments": ToolDisplay("Look for payments made twice", subject=_period),
    "vendor_position": ToolDisplay("Check one vendor's invoices", subject=about("vendor")),
}
