"""A scripted, offline walk through the product in the terminal (``enterpriseos demo``).

It builds a temporary demo company, then runs real requests through the agent and the services as different demo
users: answers computed from records, a denial, a purchase order that waits for approval, an approval by someone
else, and the audit chain check. Nothing is mocked and no network is used.
"""

from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .config import Settings
from .core import Core
from .llm.registry import DETERMINISTIC_LABEL

REFERENCE = date(2026, 11, 18)
USERS = {"finance": "usr_sofia_ricci", "hr": "usr_hannah_vogel", "employee": "usr_tom_becker",
         "buyer": "usr_stefan_novak", "procurement": "usr_luca_ferraro", "admin": "usr_marco_bellini"}
STAGE_MARK = {"ok": "[green]ok[/green]", "skipped": "[dim]skipped[/dim]", "failed": "[red]failed[/red]",
              "blocked": "[red]blocked[/red]", "waiting": "[yellow]waiting[/yellow]"}


def _ask(out: Console, core: Core, user: str, text: str) -> dict[str, Any]:
    p = core.auth.principal(USERS[user], "novatech")
    conversation = core.agent.create_conversation(p)
    run = core.agent.send_collect(p, conversation["id"], text)["run"]
    stages = "  ".join(f"{s['name'].split()[0].lower()} {STAGE_MARK.get(s['status'], s['status'])}"
                       for s in run["stages"])
    tool = run["tools"][0]["name"] if run["tools"] else "none"
    out.print(f"\n[bold cyan]{p.name}[/bold cyan] [dim]({p.role.replace('_', ' ')})[/dim]: {text}")
    out.print(f"  [dim]tool[/dim] {tool}  [dim]status[/dim] {run['status']}")
    out.print(f"  [dim]{stages}[/dim]")
    out.print(Panel(run["reply"], border_style="blue", padding=(0, 1)))
    return run


def run_demo(out: Console) -> None:
    with tempfile.TemporaryDirectory(prefix="enterpriseos-demo-") as folder:
        core = Core(Settings(home=Path(folder) / "home", today=REFERENCE))
        try:
            out.print(f"[bold]EnterpriseOS {__version__}[/bold]  demo company NovaTech Solutions, today "
                      f"{REFERENCE.isoformat()}")
            out.print(f"[dim]{DETERMINISTIC_LABEL}[/dim]")
            _ask(out, core, "finance", "Show me the outstanding invoices for this month.")
            _ask(out, core, "hr", "Show me employees currently on leave.")
            _ask(out, core, "finance", "Identify suppliers with overdue deliveries and outstanding invoices.")
            _ask(out, core, "employee", "Show me the outstanding invoices for this month.")
            preview = _ask(out, core, "buyer", "Create a purchase order for 10 laptops.")
            stefan = core.auth.principal(USERS["buyer"], "novatech")
            done = core.agent.confirm(stefan, preview["id"], preview["confirmation"]["token"])["run"]
            out.print("  [dim]Stefan confirms the preview[/dim]")
            out.print(Panel(done["reply"], border_style="blue", padding=(0, 1)))
            luca = core.auth.principal(USERS["procurement"], "novatech")
            request = core.approvals.get(luca, done["approval_request_id"])
            decided = core.approvals.decide(luca, request["id"], "approve", "Within the hardware budget.")
            order = core.db.one("SELECT number, status FROM purchase_orders WHERE id = ?", (request["subject_id"],))
            out.print(f"  [dim]Luca Ferraro approves {request['number']} in the Approval Center:[/dim] "
                      f"{order['number']} is now [bold]{order['status']}[/bold] ({decided['status']}).")

            admin = core.auth.principal(USERS["admin"], "novatech")
            trail = Table(title="Audit trail of this demo", title_justify="left", header_style="bold")
            for column in ("User", "Channel", "Action", "Result"):
                trail.add_column(column)
            rows = core.audit.list(admin, page_size=9)["items"]
            for row in reversed(rows):
                trail.add_row(row["user_name"], row["channel"], row["action"], row["result"])
            out.print()
            out.print(trail)
            check = core.audit.verify(admin)
            out.print(f"Audit chain: {check['entries_checked']} entries, "
                      + ("[green]intact[/green]" if check["ok"] else "[red]broken[/red]") + ".")
        finally:
            core.close()
