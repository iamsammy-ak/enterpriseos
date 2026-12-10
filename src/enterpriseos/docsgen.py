"""Generate ``docs/API.md`` and ``docs/AGENT.md`` from the running code, so the reference cannot drift.

``enterpriseos docs`` rewrites both files; a test fails when they are out of date.
"""

from __future__ import annotations

from typing import Any

from .agent.schemas import STAGES
from .agent.tools import registry

API_INTRO = """# EnterpriseOS API reference

Generated from the application's OpenAPI schema by `enterpriseos docs`. Do not edit by hand.
The live, interactive version is served at `/docs` (schema at `/openapi.json`).

## Conventions

- **Base URL**: `http://127.0.0.1:8800`. Everything under `/api`. Other paths serve the web app.
- **Session**: `POST /api/auth/login` with `{"user_id": "<demo user id>"}` sets the http-only cookie
  `enterpriseos_session`. Send it with every request (`credentials: "include"`). There are no passwords: this
  is a local demo sign-in. `GET /api/auth/users` lists the demo users; `GET /api/auth/me` returns the signed-in
  user, the company and the full list of permission keys the user holds.
- **Identity** always comes from the session. No request field can change who is acting.
- **Permissions**: each route below names the permission it needs. The check happens in the service layer, so the
  agent, workflows, imports and webhooks obey the same rules. A refusal is `403` with code `permission_denied` and
  `details.permission`, and it is written to the audit log.
- **Errors** have one shape: `{"error": {"code": "...", "message": "...", "details": {...}?}}`.
  Codes: `unauthenticated` (401), `permission_denied` (403), `bad_origin` (403), `not_found` (404),
  `conflict` (409, a business rule refused the change), `too_large` (413), `validation_error` (422),
  `upstream_error` (502, another system could not be reached), `internal_error` (500).
- **Lists** return `{"items": [...], "total", "page", "page_size"}` and accept `page`, `page_size` (max 500),
  `sort`, `order` (`asc`/`desc`) plus the filters listed per route. Sorting and filtering happen on the server.
- **Exports**: `.../export?format=csv|xlsx` accepts the same filters as the list and returns every matching row.
- **Periods**: `period` accepts `this_month`, `last_month`, `this_quarter`, `last_quarter`, `ytd`,
  `last_12_months`, `YYYY-MM`, `YYYY-Qn`, `last_N_days` or `YYYY-MM-DD..YYYY-MM-DD`.
- **Dates** are ISO `YYYY-MM-DD`; timestamps are ISO 8601 in UTC. Money is a number in the company currency (EUR).
- **Writes that need approval** return an `ActionOutcome`: `{"outcome": "executed" | "auto_approved" |
  "submitted_for_approval" | "drafted", "message", "record_type", "record", "approval"}`. `approval` is the
  approval request with its steps and the people who can decide the current step.
- **Simulated data**: records loaded by an integration simulator carry `source: "simulated:<connector>"`
  (and `simulated: true` where the schema has the flag). Imported rows carry `source: "import:<batch id>"`.
- **Cross-origin**: state-changing requests with an `Origin` other than the server itself or the Vite dev server
  (`http://localhost:5183`, `http://127.0.0.1:5183`) are refused.
- **Agent streaming**: `POST /api/agent/ask` and `POST /api/agent/conversations/{id}/messages` answer with
  `text/event-stream` unless `?stream=false` is given; see `docs/AGENT.md` for the events.
"""

BLOCKS = """## Result blocks

Every agent reply carries `blocks`, rendered in order. Each block has a `type`:

| Type | Fields |
| --- | --- |
| `kpis` | `title`, `items: [{label, value, format: number|currency|percent|text|days, detail, tone}]` |
| `table` | `title`, `columns: [{key, label, type: text|number|currency|percent|date|status|days}]`, `rows` (at most 50), `row_count`, `total_rows`, `truncated`, `totals`, `link`, `note` |
| `chart` | `title`, `kind: bar|line|area|stacked_bar`, `x_key`, `series: [{key, label, format}]`, `data` |
| `comparison` | `title`, `criteria: [{key, label, direction, weight, unit}]`, `items: [{id, number, name, supplier_id, values, scores, total_score, rank, recommended}]`, `weights`, `recommendation`, `price_basis`, `note` |
| `record` | `title`, `record_type`, `id`, `number`, `status`, `fields: [{label, value, format}]`, `link`, `simulated` |
| `report` | `title`, `markdown`, `downloads: [{label, format, url}]`, `sections: [{heading, text, table}]` |
| `notice` | `tone: info|success|warning|error|simulated|denied`, `title`, `text`, `link` |
| `action_preview` | `title`, `summary`, `tool`, `tool_title`, `risk`, `fields`, `lines` (a table block or null), `approval: {required, policy_rule, steps, auto_approved, blocked, note}`, `warnings`, `confirmation: {run_id, token, expires_at}` |
| `approval_status` | `request_id`, `number`, `status`, `title`, `amount`, `policy_rule`, `auto_approved`, `waiting_for`, `waiting_for_role`, `steps: [{position, role, approvers, status, escalated_from, decided_by, decided_at, comment}]`, `link` |
| `question` | `prompt`, `field`, `options: [{label, value, description?}]`, `free_text` |

A table block can be downloaded with `GET /api/agent/runs/{run_id}/blocks/{index}/export?format=csv|xlsx`
(the rows shown in the block, at most 50).

To confirm an `action_preview`, call `POST /api/agent/runs/{run_id}/confirm` with `{"token": "<confirmation.token>"}`;
to drop it, `POST /api/agent/runs/{run_id}/cancel`. The token is bound to the run, the user and the exact
arguments that were previewed, and it expires (`expires_at`).

To answer a `question`, send the next message in the same conversation with
`{"text": "<what the user typed or the option label>", "answer": {"run_id", "field", "value", "label"}}`
(or simply the typed text).
"""

EVENTS = """## Stream events

`POST /api/agent/ask` (and the conversation messages route) streams server-sent events in this order.
With `?stream=false` the same information arrives as one JSON object `{conversation_id, message, run}`.

| Event | Data |
| --- | --- |
| `run` | `{run_id, conversation_id, user_message_id, engine: deterministic|model, model}` |
| `stage` | one of the nine stages: `{index, key, name, status: running|ok|skipped|failed|blocked|waiting, detail, duration_ms}`; each stage is sent when it starts (`running`) and again when it ends |
| `plan` | `{steps: [{n, text, tool}], tools: [{name, title, module, risk}]}` |
| `tool` | `{name, title, module, risk, args, status: planned|started|executed|previewed|denied|failed, result_status, summary, duration_ms, checks}` |
| `block` | `{index, block}`: one result block |
| `confirmation` | `{run_id, tool, risk, summary, token, expires_at}` when an action waits for the user |
| `message` | the stored assistant message including the full `run` object |
| `done` | `{run_id, status, outcome}` |
| `error` | `{code, message}` if the stream itself failed |

Run `status`: `completed`, `needs_input` (a question was asked), `awaiting_confirmation` (an action preview is
waiting), `awaiting_approval` (executed, and an approval request is pending), `denied` (the user's role may not
do this; nothing was read or changed), `failed`, `cancelled`.
"""

RISKS = """## Risk tiers

| Tier | What | Default behaviour |
| --- | --- | --- |
| `read` | Queries and reports | Runs immediately if the user holds the permission. |
| `low` | Drafts and self-service: draft requisition, own leave request, task, report | Executes and reports. An administrator can switch this tier to ask first. |
| `medium` | Creates an obligation or changes shared records: submit requisition, create invoice, record expense, import data, run workflow | Shows an action preview and waits for confirmation. An administrator can switch this tier to execute directly. |
| `high` | Purchase orders, payments, budget changes, approval decisions | Always a confirmation, and the approval chain from the policy. Not configurable. The agent never approves on behalf of the requester. |
"""


def _type(schema: dict[str, Any]) -> str:
    """A short, readable rendering of a JSON-schema type."""
    if "$ref" in schema:
        return schema["$ref"].split("/")[-1]
    if "anyOf" in schema:
        parts = [_type(part) for part in schema["anyOf"]]
        inner = " or ".join(p for p in parts if p != "null")
        return f"{inner} or null" if "null" in parts else inner
    if "allOf" in schema:
        return " and ".join(_type(part) for part in schema["allOf"])
    if "enum" in schema:
        return " | ".join(f'"{value}"' for value in schema["enum"])
    kind = schema.get("type")
    if kind == "array":
        return f"list of {_type(schema.get('items', {}))}"
    if kind == "object":
        extra = schema.get("additionalProperties")
        return f"map of {_type(extra)}" if isinstance(extra, dict) and extra else "object"
    if kind == "null":
        return "null"
    return kind or "any"


def _cell(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _schema_table(name: str, schema: dict[str, Any]) -> list[str]:
    lines = [f"### {name}", ""]
    if schema.get("description"):
        lines += [_cell(schema["description"]), ""]
    properties = schema.get("properties") or {}
    if not properties:
        lines += [f"Type: {_type(schema)}.", ""]
        return lines
    required = set(schema.get("required") or [])
    lines += ["| Field | Type | Required | Description |", "| --- | --- | --- | --- |"]
    for field, spec in properties.items():
        lines.append(f"| `{field}` | {_cell(_type(spec))} | {'yes' if field in required else 'no'} | "
                     f"{_cell(spec.get('description'))} |")
    if schema.get("additionalProperties") is True:
        lines.append("| *(more)* | any | no | Further fields of the underlying record are passed through. |")
    lines.append("")
    return lines


def _body(operation: dict[str, Any]) -> str:
    content = (operation.get("requestBody") or {}).get("content") or {}
    if "application/json" in content:
        return f"JSON `{_type(content['application/json'].get('schema', {}))}`"
    if "multipart/form-data" in content:
        schema = content["multipart/form-data"].get("schema", {})
        return f"multipart form `{_type(schema)}`"
    return ""


def _response(operation: dict[str, Any]) -> str:
    ok = (operation.get("responses") or {}).get("200") or {}
    content = ok.get("content") or {}
    if "application/json" in content:
        schema = content["application/json"].get("schema") or {}
        rendered = _type(schema) if schema else "any"
        return f"JSON `{rendered}`" if rendered not in ("any", "object") else "JSON object"
    if content:
        return ", ".join(sorted(content))
    return "see description"


def api_markdown(openapi: dict[str, Any]) -> str:
    """The whole API reference: an index, every route with permission and shapes, and every schema."""
    groups: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for path, operations in openapi["paths"].items():
        for method, operation in operations.items():
            tag = (operation.get("tags") or ["Other"])[0]
            groups.setdefault(tag, []).append((method.upper(), path, operation))
    total = sum(len(items) for items in groups.values())
    lines = [API_INTRO, f"## Routes ({total})", ""]
    for tag, items in groups.items():
        lines += [f"### {tag}", "", "| Method | Path | Permission | Summary |", "| --- | --- | --- | --- |"]
        for method, path, operation in items:
            lines.append(f"| {method} | `{path}` | {_cell(operation.get('x-permission', 'signed in'))} | "
                         f"{_cell(operation.get('summary'))} |")
        lines.append("")
    lines += ["## Route details", ""]
    for tag, items in groups.items():
        lines += [f"### {tag}", ""]
        for method, path, operation in items:
            lines += [f"#### {method} `{path}`", "", _cell(operation.get("summary")), ""]
            if operation.get("description"):
                lines += [_cell(operation["description"]), ""]
            lines.append(f"- Permission: {_cell(operation.get('x-permission', 'signed in'))}")
            if operation.get("x-permission-note"):
                lines.append(f"- Note: {_cell(operation['x-permission-note'])}")
            for parameter in operation.get("parameters") or []:
                if parameter.get("in") == "cookie":
                    continue
                spec = parameter.get("schema") or {}
                default = f", default `{spec['default']}`" if spec.get("default") is not None else ""
                text = f": {_cell(parameter.get('description'))}" if parameter.get("description") else ""
                lines.append(f"- {parameter['in'].title()} `{parameter['name']}` ({_cell(_type(spec))}"
                             f"{', required' if parameter.get('required') else ''}{default}){text}")
            body = _body(operation)
            if body:
                lines.append(f"- Body: {body}")
            lines.append(f"- Response: {_response(operation)}")
            lines.append("")
    lines += ["## Schemas", ""]
    for name, schema in sorted((openapi.get("components") or {}).get("schemas", {}).items()):
        lines += _schema_table(name, schema)
    return "\n".join(lines).rstrip() + "\n"


def agent_markdown(dev_set: dict[str, Any] | None = None) -> str:
    """The agent reference: stages, risk tiers, events, result blocks and every tool."""
    tools = registry.all_tools()
    lines = [
        "# EnterpriseOS agent reference", "",
        "Generated from the tool registry by `enterpriseos docs`. Do not edit by hand.", "",
        "The agent turns a request into typed tool calls. With no language model connected it is a deterministic",
        "engine: rules recognise the request, tools compute the answer from the records, and the reply is written",
        "from the tool results. A connected model may plan (choose tools and arguments) and phrase the reply; the",
        "tools still run in code, under the signed-in user's permissions, and a reply that cites a figure or record",
        "number missing from the results is replaced by the deterministic text.", "",
        "Every tool calls the same services as the UI as the signed-in user, so the agent can never do more than",
        "that user. Requests it cannot map to a tool with enough confidence are declined, not guessed.", "",
        "## Stages", "", "Each request passes nine recorded stages:", ""]
    lines += [f"{index}. **{name}** (`{key}`)" for index, (key, name) in enumerate(STAGES, start=1)]
    lines += ["", RISKS, EVENTS, BLOCKS, f"## Tools ({len(tools)})", "",
              "| Tool | Module | Risk | Permission (any one) | What it does |", "| --- | --- | --- | --- | --- |"]
    for tool in tools:
        lines.append(f"| `{tool.name}` | {tool.module} | {tool.risk} | {_cell(tool.missing())} | "
                     f"{_cell(tool.description)} |")
    lines += ["", "Department-scoped permissions are checked again by the service: for example "
                  "`procurement.po.prepare` only works for members of the Procurement department.", "",
              "## Tool details", ""]
    for tool in tools:
        lines += [f"### `{tool.name}`: {tool.title}", "", _cell(tool.description), "",
                  f"- Module: {tool.module}. Risk tier: **{tool.risk}**. Permission: {_cell(tool.missing())}.",
                  f"- Opens: `{tool.link}`"]
        if tool.plan:
            lines.append("- Plan shown to the user: " + " ".join(f"({n}) {step}" for n, step in
                                                                 enumerate(tool.plan, start=1)))
        arguments = tool.describe()["arguments"]
        if arguments:
            lines.append("- Arguments: " + "; ".join(
                f"`{a['name']}`{'' if a['required'] else ' (optional)'}"
                + (f": {_cell(a['description'])}" if a["description"] else "") for a in arguments))
        if tool.examples:
            lines.append("- Example requests: " + "; ".join(f"\"{example}\"" for example in tool.examples))
        if tool.name == "documents.process_invoice":
            lines.append("- Needs an attached document (`POST /api/agent/attachments`, then send its id in "
                         "`attachment_ids`).")
        lines.append("")
    if dev_set:
        scope, out = dev_set["in_scope"], dev_set["out_of_scope"]
        wrong = dev_set.get("wrong_tool", {}).get("count", 0)
        lines += ["## How requests are recognised, and how that is measured", "",
                  "The recogniser first decides what kind of request it has: a question or a request to be shown "
                  "something, an instruction to change something, or an instruction it has no tool for. A question "
                  "is never routed to a tool that changes records, and an instruction is never answered with an "
                  "unrelated list. It then scores the rules; each required concept must rest on different words of "
                  "the request. The confidence is lowered when a second tool fits almost as well, when the match "
                  "rests on vague words only, when a one-word rule leaves much of the request unexplained, when the "
                  "verb of an instruction was not understood, or when the request asks to change many records at "
                  "once. Below the threshold the agent declines and lists the closest capabilities.", "",
                  f"`evals/router_dev.jsonl` holds {dev_set['cases']} labelled phrasings. Latest run "
                  f"(`enterpriseos eval router`): {scope['correct']} of {scope['cases']} requests routed to the "
                  f"right tool, {wrong} to a wrong tool, {out['declined']} of {out['cases']} out-of-scope requests "
                  "declined. This is a development set: the rules were tuned with these phrasings in view, so it "
                  "shows coverage, not generalisation. Results on independent sets, with wrong-tool and declined "
                  "counts reported separately, are in `evals/results/` and summarised in the README.", ""]
    return "\n".join(lines).rstrip() + "\n"


def openapi_schema() -> dict[str, Any]:
    """The OpenAPI schema of the application (built on an empty temporary data folder)."""
    import tempfile
    from pathlib import Path

    from .app import create_app
    from .config import Settings

    with tempfile.TemporaryDirectory(prefix="enterpriseos-docs-") as folder:
        application = create_app(Settings(home=Path(folder) / "home", seed_demo=False))
        try:
            return application.openapi()
        finally:
            application.state.core.close()
