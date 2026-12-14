"""`GET /v1/finance/holds/{invoice_id}/evidence`: the evidence record of the holds on one invoice, as a printable page, a CSV or plain text (docs/TOOL_PATTERNS.md 196).

Staff only, for the caller's own tenant: it is the team's record of who phoned which number and who lifted a hold, not a customer's. A read: it changes nothing, and the page carries no script and
no outside file. What it says is stored facts and the callback rule's reading of them; no model wrote any of it.
"""
import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response

from app.adapters.inbound.api.deps import get_staff_ctx
from app.core.config import settings
from app.core.domain_access import is_enabled
from app.core.security import SecurityCtx
from app.domains.finance import usecases

router = APIRouter(tags=["finance"])

MEDIA = {"html": "text/html; charset=utf-8", "csv": "text/csv; charset=utf-8", "text": "text/plain; charset=utf-8"}
# The page shows text other people wrote (an email's sender, a note): nothing in it may run or load, whatever got through the escaping.
HEADERS = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@router.get(
    "/v1/finance/holds/{invoice_id}/evidence",
    response_class=Response,
    responses={
        200: {"description": "The record, in the form asked for.", "content": {"text/html": {}, "text/csv": {}, "text/plain": {}}},
        403: {"description": "The caller is not staff."},
        404: {"description": "No hold was ever recorded on this invoice, or the finance domain is not enabled."},
    },
)
async def hold_evidence(
    invoice_id: Annotated[str, Path(min_length=1, max_length=64, description="The ERP invoice id, as `list_pending_actions` prints it.")],
    form: Annotated[Literal["html", "csv", "text"], Query(alias="format", description="`html` is a page to print or save as a PDF; `csv` one row per event; `text` the lines the agent shows.")] = "html",
    ctx: SecurityCtx = Depends(get_staff_ctx),
) -> Response:
    """Every hold ever recorded on the invoice, open or released, with the email it names, the numbers the firm already had, any phone or email replaced around the email, each call, and
    who lifted the hold and why, ending in whether that meets the callback rule. Only the caller's own tenant is read."""
    if not is_enabled("finance", settings):
        raise HTTPException(404, "The finance domain is not enabled on this deployment.")
    body = await usecases.hold_evidence(ctx["tenant"], invoice_id, form, datetime.now(UTC))
    if body is None:
        raise HTTPException(404, f"No hold was ever recorded on invoice {invoice_id}.")
    headers = dict(HEADERS)
    if form == "csv":
        headers["Content-Disposition"] = f'attachment; filename="hold-evidence-{re.sub(r"[^A-Za-z0-9._-]", "_", invoice_id)}.csv"'
    return Response(body, media_type=MEDIA[form], headers=headers)
