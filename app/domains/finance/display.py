"""How a person is told about the finance domain's tools (`ToolDisplay`, specs/025). The four reads and `list_pending_actions` have no approval card; `post_match` and
`hold_payment` do, and say that they only record: nothing is paid, posted or sent by either."""
from collections.abc import Mapping
from typing import Any

from app.agent.tools.display import about, arg, matched
from app.ports.outbound.domains import Effect, ToolDisplay

_QUEUE = "Pending actions (the books and the payment run read them)"
_TEAM = "The finance team"


def _period(args: Mapping[str, Any]) -> str | None:
    return f"{args['start']} to {args['end']}" if args.get("start") and args.get("end") else None


def _pair(args: Mapping[str, Any]) -> str | None:
    return f"{args['bank_line_id']} -> {args['invoice_id']}" if args.get("invoice_id") and args.get("bank_line_id") else None


TOOL_DISPLAY: dict[str, ToolDisplay] = {
    "reconciliation_summary": ToolDisplay("Summarise a period's reconciliation", subject=_period),
    "list_exceptions": ToolDisplay("List the lines a person should look at", subject=_period),
    "find_duplicate_payments": ToolDisplay("Look for payments made twice", subject=_period),
    "vendor_position": ToolDisplay("Check one vendor's invoices", subject=about("vendor")),
    "list_pending_actions": ToolDisplay("List the matches and holds waiting to be carried out"),
    "post_match": ToolDisplay(
        "Record a match for the books",
        describe=lambda args: Effect(
            f"Records that bank line {arg(args, 'bank_line_id')} settles invoice {arg(args, 'invoice_id')}, if the reconciliation rules matched that pair. Nothing is posted to the ERP by this call.",
            target=_QUEUE,
            visible_to=_TEAM,
            fields=(("Invoice", arg(args, "invoice_id")), ("Bank line", arg(args, "bank_line_id"))),
        ),
        summarize=matched(r"^Recorded pending action #(\d+)", "Match recorded as pending action #{}"),
        subject=_pair,
        claims=(r"\b(?:posted|recorded)\s+(?:the\s+|that\s+)?match(?:es)?\b", r"\bmatch(?:es)?\s+(?:was\s+|were\s+|has been\s+|have been\s+)?(?:posted|recorded)\b"),
    ),
    "hold_payment": ToolDisplay(
        "Hold an invoice's payment",
        describe=lambda args: Effect(
            f"Marks invoice {arg(args, 'invoice_id')} as not to be paid yet ({arg(args, 'reason')}). It only blocks: nothing is paid, posted or sent.",
            target=_QUEUE,
            visible_to=_TEAM,
            fields=(("Invoice", arg(args, "invoice_id")), ("Reason", arg(args, "reason"))),
        ),
        summarize=matched(r"^Recorded pending action #(\d+)", "Hold recorded as pending action #{}"),
        subject=about("invoice_id"),
        claims=(
            r"\b(?:held|put a hold on|placed a hold on|blocked)\s+(?:the\s+|that\s+|this\s+)?(?:payment|invoice)\b",
            r"\b(?:payment|invoice)\s+(?:was\s+|has been\s+)?(?:held|blocked)\b",
            r"\bhold\s+(?:was\s+|has been\s+)?(?:placed|recorded)\b",
        ),
    ),
}
