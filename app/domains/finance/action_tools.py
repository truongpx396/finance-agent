"""The finance domain's two writes and the read of them: `post_match`, `hold_payment`, `list_pending_actions` (docs/FINANCE_CLOSE.md).

Both writes only RECORD a decision in `fin_pending_actions`; nothing here moves money, posts to the ERP or tells a vendor anything. Each is `mutating`, so the graph pauses for an
approver of the domain before it runs (Principle II), and neither is `auto_approvable`: a hold is read back by the payment run and a posted match by the books, which are not
"read only by a call that asks for it" (pattern 134). What the model supplies is two ids; whether the rules support the claim, and the amount, are re-derived in
`usecases.py`, so a model that names a pair the rules never made gets a refusal, not a row. A cron or other unattended job calls the use cases directly, never these tools.
"""
from enum import StrEnum
from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool
from pydantic import BaseModel, Field, field_validator

from app.core.security import SecurityCtx
from app.core.tool_idempotency import idempotent
from app.core.tool_runtime import NO_CTX_REFUSAL, arun_with_timeout
from app.core.tool_schema import ToolArgs
from app.domains.finance import usecases
from app.domains.finance.tools import MAX_LISTED, ctx_or_refuse, money


class HoldReason(StrEnum):
    LIKELY_DUPLICATE = "likely_duplicate"
    BANK_DETAILS_CHANGED = "bank_details_changed"


class PostMatchArgs(BaseModel):
    invoice_id: str = Field(..., description="The ERP invoice id, exactly as a tool printed it (for example ERP-12).", min_length=1, max_length=64)
    bank_line_id: str = Field(..., description="The bank line id that settles it, exactly as a tool printed it.", min_length=1, max_length=64)
    tool_call_id: Annotated[str, InjectedToolCallId]

    @field_validator("invoice_id", "bank_line_id")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be empty")
        return v.strip()


class HoldPaymentArgs(BaseModel):
    invoice_id: str = Field(..., description="The ERP invoice id to hold, exactly as a tool printed it.", min_length=1, max_length=64)
    reason: HoldReason = Field(
        ...,
        description="likely_duplicate: the reconciliation rules see this invoice as a later copy of another one. bank_details_changed: its vendor asked to be paid elsewhere "
        "and nothing has confirmed it.",
    )
    tool_call_id: Annotated[str, InjectedToolCallId]

    @field_validator("invoice_id")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be empty")
        return v.strip()


def _said(out: usecases.ActionOutcome, what: str) -> str:
    if out.status == "refused":
        return f"Not recorded: {out.why}"
    if out.status == "already_recorded":
        return f"Already recorded as pending action #{out.action_id}; nothing new was recorded."
    assert out.invoice is not None and out.amount is not None  # a recorded outcome always carries both
    return (
        f"Recorded pending action #{out.action_id}: {what} for invoice {out.invoice.number} ({out.invoice.id}), {money(out.amount, out.invoice.currency)}. "
        "It is open; nothing was paid, posted or sent."
    )


async def _post_match_impl(invoice_id: str, bank_line_id: str, ctx: SecurityCtx, tool_call_id: str) -> str:
    out = await usecases.post_match(ctx["tenant"], ctx["principal"], invoice_id, bank_line_id, tool_call_id)
    return _said(out, f"post bank line {bank_line_id} as settling it")


@tool(args_schema=PostMatchArgs)
async def post_match(invoice_id: str, bank_line_id: str, config: RunnableConfig, tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
    """Record that one bank line settles one invoice, for the books to post. Only a pair the reconciliation rules matched exactly, or matched with a fee netted off, is accepted;
    a part-payment, a duplicate or an unplaced line is a person's to resolve and is refused. A person approves each call before it runs, and the result says what was recorded."""
    ctx = ctx_or_refuse(config, "post_match")
    if ctx is None:
        return NO_CTX_REFUSAL
    return await idempotent(
        tool_call_id=tool_call_id,
        ctx=ctx,
        config=config,
        tool_name="post_match",
        fn=lambda: arun_with_timeout(_post_match_impl, invoice_id, bank_line_id, ctx, tool_call_id),
    )


async def _hold_payment_impl(invoice_id: str, reason: str, ctx: SecurityCtx, tool_call_id: str) -> str:
    out = await usecases.hold_payment(ctx["tenant"], ctx["principal"], invoice_id, reason, tool_call_id)
    return _said(out, f"hold payment ({reason})")


@tool(args_schema=HoldPaymentArgs)
async def hold_payment(invoice_id: str, reason: HoldReason, config: RunnableConfig, tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
    """Record that an invoice must not be paid yet, so the next payment run skips it. It only blocks: it never pays, posts or contacts a vendor. A hold for `likely_duplicate`
    is accepted only for a later copy of another invoice (the original is never held); `bank_details_changed` needs only an unsettled invoice. A person approves each call."""
    ctx = ctx_or_refuse(config, "hold_payment")
    if ctx is None:
        return NO_CTX_REFUSAL
    return await idempotent(
        tool_call_id=tool_call_id,
        ctx=ctx,
        config=config,
        tool_name="hold_payment",
        fn=lambda: arun_with_timeout(_hold_payment_impl, invoice_id, HoldReason(reason).value, ctx, tool_call_id),
    )


class ListPendingArgs(ToolArgs):
    kind: usecases.ActionKind | None = Field(..., description="post_match or hold_payment to see only those. Pass null for both.")


async def _list_pending_impl(kind: str | None, ctx: SecurityCtx) -> str:
    rows = await usecases.open_actions(ctx["tenant"], kind)
    if not rows:
        return "No open pending actions. Source: fin_pending_actions (0 open rows)."
    shown = [
        f"- #{a.id} {a.kind}: invoice {a.invoice_id}"
        + (f", bank line {a.bank_line_id}" if a.bank_line_id else "")
        + f", {money(a.amount, a.currency)}, {a.reason}"
        for a in rows[:MAX_LISTED]
    ]
    more = f"\n(+{len(rows) - MAX_LISTED} more not shown)" if len(rows) > MAX_LISTED else ""
    return f"{len(rows)} open pending action(s):\n" + "\n".join(shown) + more + f"\nSource: fin_pending_actions ({len(rows)} open rows)."


@tool(args_schema=ListPendingArgs)
async def list_pending_actions(config: RunnableConfig, kind: usecases.ActionKind | None = None) -> str:
    """The matches and holds already recorded and still waiting for the books or the payment run. Look here before proposing a hold or a posting, so the same decision is not
    proposed twice."""
    ctx = ctx_or_refuse(config, "list_pending_actions")
    if ctx is None:
        return NO_CTX_REFUSAL
    return await arun_with_timeout(_list_pending_impl, kind.value if kind else None, ctx)


ACTION_TOOLS = [post_match, hold_payment, list_pending_actions]

ACTION_TOOL_CAPABILITIES = {"post_match": "mutating", "hold_payment": "mutating", "list_pending_actions": "read_only"}
