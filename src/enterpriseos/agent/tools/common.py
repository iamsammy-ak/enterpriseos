"""Small helpers shared by the tool modules."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

from ...util import Period, fmt_eur, fmt_pct, month_end, quarter_end, quarter_of
from ..schemas import ToolContext

eur = fmt_eur
pct = fmt_pct


def plural(count: float, singular: str, many: str | None = None) -> str:
    """``3 invoices`` / ``1 invoice``."""
    word = singular if count == 1 else (many or singular + "s")
    return f"{count:g} {word}"


def whole_period_end(window: Period) -> date:
    """The last day of a period that is still running (a to-date window ends today)."""
    if not window.to_date:
        return window.end
    key = window.key
    if key == "this_month" or re.fullmatch(r"\d{4}-\d{2}", key):
        return month_end(window.start)
    if key == "this_quarter" or "-Q" in key:
        return quarter_end(window.start.year, quarter_of(window.start))
    if key == "ytd" or re.fullmatch(r"\d{4}", key):
        return date(window.start.year, 12, 31)
    if key == "this_week":
        return window.start + timedelta(days=6)
    return window.end


def link(path: str, **params: Any) -> str:
    query = {k: v for k, v in params.items() if v not in (None, "", False)}
    return f"{path}?{urlencode(query)}" if query else path


def approval_preview(ctx: ToolContext, request_type: str, amount: float | None, department_id: str | None = None,
                     requester_id: str | None = None) -> dict[str, Any]:
    """The approval rule and approvers that would apply, for an action preview."""
    chain = ctx.core.approvals.describe_chain(ctx.p, request_type, amount, department_id, requester_id)
    if chain["auto_approved"]:
        note = "The policy approves this automatically."
    elif chain["blocked"]:
        note = chain["policy_rule"]
    else:
        people = "; then ".join(f"{s['role_name']} ({', '.join(s['approvers'])})"
                                + (" [escalated: you cannot approve your own request]" if s["escalated_from"] else "")
                                for s in chain["steps"])
        note = f"Needs approval by {people}. I can submit it; I cannot approve it."
    return {**chain, "note": note}


def who_decides(approval: dict[str, Any] | None) -> str:
    if not approval or approval.get("status") != "pending":
        return ""
    people = ", ".join(approval.get("waiting_for") or []) or "an approver"
    return f"{approval.get('waiting_for_role') or 'Approver'} ({people})"
