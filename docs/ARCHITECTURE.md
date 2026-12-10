# Architecture

EnterpriseOS is one Python process: a FastAPI application that serves a JSON API under `/api` and the built web
app from `src/enterpriseos/web`. Data lives in one SQLite file (WAL mode) inside a data folder. There is no ORM and
no background service other than a small thread that delivers outbound webhooks.

The design has one rule that everything else follows from: **every caller goes through the service layer as a
`Principal`**. The UI, the agent, workflows, imports and webhooks cannot reach the database any other way, so a
permission or an approval rule cannot be bypassed by choosing a different door.

```mermaid
flowchart TB
    subgraph callers[Callers]
        UI[Web app]
        AG[Agent tools]
        WF[Workflow steps]
        IMP[Imports]
        WH[Inbound webhooks]
    end
    API[api/ thin routers<br/>session -> Principal]
    subgraph services[services/ : business rules and every permission check]
        FIN[Finance] --- HR[HR] --- PROC[Procurement] --- OPS[Projects, Sales, Documents]
        APPR[Approvals] --- AUD[Audit log] --- INT[Integration Hub]
    end
    DB[(SQLite: store/)]
    UI --> API --> services
    AG --> services
    WF --> services
    IMP --> services
    WH --> services
    services --> DB
```

## Layers

| Folder | Role |
| --- | --- |
| `store/` | `schema.py` (tables, indexes, triggers, migrations by version) and `db.py` (one connection per thread, re-entrant write transactions, hooks that run after commit or after rollback, savepoints). |
| `services/` | One class per domain. All business rules, all permission checks, all audit entries. Every public method takes a `Principal` first. |
| `api/` | Routers: parse the request, resolve the `Principal` from the session cookie, call one service method, return its result. Each route declares its permission in the OpenAPI schema (`x-permission`), which is where `docs/API.md` comes from. |
| `agent/` | Recogniser, planner, tool registry, orchestrator, verification, narration, the optional model path. |
| `connectors/` | The 21 integration cards, safe outbound HTTP, simulators, webhooks. |
| `workflows/` | Graph model, templates, step executors, the engine. |
| `seed/` | The deterministic demo company. |
| `llm/` | Provider clients for the optional model (OpenAI, Anthropic, Gemini, OpenRouter, Ollama) over `httpx`. |
| `core.py` | `Core`: the container that owns the database and every service. `app.py` builds the FastAPI app around one `Core`. |

## Identity and permissions

A `Principal` carries the user, role, company, employee record, department, the set of permission keys and the
channel (`ui`, `agent`, `workflow`, `integration`). It is built from the signed session cookie only; nothing in a
request body or header can change who is acting.

Permissions are data: the table `role_permissions` maps roles to permission keys, and an administrator can edit the
matrix. Services ask `p.can("finance.read")`, never "is this user a finance manager". Three things refine that:

- **Scopes.** Many reads have three widths: everything, the caller's department, the caller's own records. The
  service picks the widest one the permissions allow and puts it into the SQL `WHERE` clause, so a narrower user
  gets fewer rows rather than an error. Money fields on an employee profile are removed per field.
- **Department-bound permissions.** `procurement.po.prepare` only works for members of the Procurement department,
  `sales.manage` for Sales, `projects.manage_dept` for the caller's own department.
- **Segregation of duties.** The administrator role can never hold approval, salary, payroll or finance
  permissions, and must keep `admin.manage`; the matrix editor refuses such a change. Two system roles
  (`integration`, `workflow`) exist only for automation, cannot sign in and cannot be edited.

A refusal raises `PermissionDenied`, which is written to the audit log even when the surrounding transaction rolls
back (the entry is deferred until after the rollback).

Every business table has `company_id`, and every query is scoped by the company in the session.

## Approvals

`approval_policies` hold amount bands per request type (purchase requisition, purchase order, expense, leave,
supplier payment, invoice posting, budget change, salary change, employee change, policy change). Submitting
creates an `approval_request` with ordered `approval_steps`. Rules enforced in `ApprovalService`:

- the requester can never decide their own request; a step nobody but the requester could decide is escalated;
- only a holder of the step's role (and, for department managers, the right department) can decide it;
- steps are decided in order, a rejection needs a comment and ends the request;
- the business effect (post the payment, apply the budget, mark the order approved) runs in a handler when the
  last step is approved, in the same transaction as the decision.

The database repeats the most important guard: triggers reject any direct update that moves a record to `approved`
without a fully approved request, and an order can only become `issued` from `approved`.

## Audit log

Every write, every denial, every agent run and every workflow run appends a row to `audit_log`. Triggers make the
table append-only. Each row stores `sha256(previous hash | canonical JSON of the row)`, one chain per company, so
`GET /api/audit/verify` can recompute the chain and report the first row that was altered or removed.
Who may read the log is scoped like everything else: own entries, the department, a domain, or everything.

## Demo data

`seed/build.py` builds NovaTech from a fixed random seed relative to a **reference date** (the day the data folder
is created, stored in the database). Amounts and dates are generated, then a small number of records are adjusted
so that the situations the product talks about are literally true on any reference date: five overdue supplier
invoices, eight pending leave requests, procurement spend 12% above the same period of last quarter, recruitment
12% over a EUR 60,000 budget, a customer with EUR 184,000 more than 60 days overdue, and so on. The ledger is
double-entry and the dashboard figures are sums over the same records; tests check both.

## The agent

A request passes nine recorded stages. Each is streamed to the client and stored with the run.

1. **Intent recognition.** `agent/intents.py` maps words and phrases to concepts (with tolerance for one typo in
   longer words), adds pseudo-concepts for what `agent/entities.py` found (dates, amounts, record numbers, names
   from the directory), and scores a table of rules. The best rule wins only if its confidence reaches 0.6; a
   close runner-up or too many words that were not understood lower the confidence. Below the threshold the agent
   says it did not understand and suggests things it can do. It does not guess.
2. **Context retrieval.** The page the user is on, attachments, and the pending question of the conversation.
3. **Permission validation.** The tool's permission is checked against the user before anything is read.
4. **Action planning.** The plan shown to the user is the tool's declared plan.
5. **Tool selection.** Arguments are validated with the tool's Pydantic model; a missing required argument becomes
   a `question` block with options, and the answer continues the same request.
6. **Execution.** Tools call services as the user on the `agent` channel. What happens depends on the risk tier:
   reads and low-risk drafts run; medium and high-risk actions return an `action_preview` and wait. The
   confirmation token is an HMAC over the run id, the user id and a hash of the previewed arguments, and it
   expires, so it cannot be replayed for another run, user or payload.
7. **Result verification.** Each tool names the records it wrote and the state they should be in; the engine reads
   them back. Tables are checked against their own totals.
8. **Audit logging.** One entry with the request text, the plan, the tool and what was accessed.
9. **Response.** The reply text is assembled from the tool's own summary.

**Optional model.** If an administrator connects a model, it may do two things: propose the plan (a JSON list of
tools and arguments, validated against the tools this user may call, with one repair round) and phrase the reply.
Tools still execute in code. A reply that contains a number or a record number that is not in the result blocks is
discarded and the deterministic text is used. If the model fails, the deterministic engine answers and says so.
Tests use a scripted fake model; nothing in the test suite calls a provider.

`docs/AGENT.md` lists every tool with its risk tier, permission and example phrasings.

## Integration Hub

Each card is a `Connector` with `test_connection` and `sync`. A card's status is one of `not_connected`,
`needs_configuration`, `connected`, `simulated`, `error`, and `connected` is only ever written after a real check
against the real system succeeded.

- **Working today:** file import (.xlsx, .csv), a Google Sheet published as CSV, a REST endpoint returning JSON,
  outbound webhooks (also used for n8n and Zapier), inbound webhooks, and CompanyBrain (health check and
  `knowledge.ask`).
- **Stubs with simulators:** the 14 systems that need OAuth client registration or database drivers report
  exactly what is missing and never become `connected`. Their simulator loads a small bundled fixture tagged
  `source = 'simulated:<key>'`; those records are marked wherever they appear and are removed in one step.

**Imports** (`services/imports.py`) share one pipeline for files and pulls: stage the rows, detect the record
type, map columns by header similarity, validate every row, then write the valid rows through the normal
services inside one transaction (each row in a savepoint), tagged `source = 'import:<batch>'`. Natural keys make
a second import of the same file a no-op. Undo removes the batch unless later records depend on it.

**Webhooks** (`connectors/webhooks.py`): outbound deliveries are signed with HMAC-SHA256 over
`"<timestamp>.<body>"`, sent by a worker thread and logged with status and duration; a subscription receives
events only after a test delivery got a 2xx. Inbound endpoints authenticate with a per-subscription token and
create drafts as the restricted `integration` identity.

All outbound HTTP goes through `connectors/http.py`: http/https only, a timeout, a response size cap, no redirects.
Secrets (model keys, the REST auth header, the CompanyBrain token) are stored in `credentials.json` in the data
folder, never in the database and never returned by the API.

## Workflows

A workflow is a stored graph of `trigger`, `action`, `condition`, `approval` and `end` nodes. The engine
(`workflows/engine.py`) validates graphs (one trigger, known steps, both branches on a condition, no loops) and
walks them step by step, recording each step's output or error.

- A manual run executes as the user who started it; a run started by a domain event executes as the restricted
  `workflow` identity. Steps are service calls, so a step fails with the same refusal the user would get.
- An `approval` node requests or finds the approval request and pauses the run. When that request is decided
  (event `approval.decided`) the run resumes, or ends if it was rejected. The engine cannot decide a request.
- Events from imported or simulated records do not start workflows.
- Run details are shown to people who may read that domain; others see only the name and status.

## Security model

- Binds to 127.0.0.1 by default. Host header allow-list; state-changing requests from another origin are refused.
- Session cookie: http-only, same-site, signed with a random secret generated into the data folder.
- Demo sign-in has no passwords. This is a local demonstration; a deployment would put SSO/OIDC in front and map
  the identity to a user. The permission model does not depend on how the session was established.
- Uploads: size cap, extension allow-list, stored under generated ids, never under a user-supplied path.
- SQL is parameterised; sort keys are mapped through an allow-list.

## Tests

`tests/` runs offline against temporary data folders with a pinned date. The demo company is seeded once per
session and copied per test. The files map to the guarantees above: `test_seed`, `test_permissions`,
`test_approvals`, `test_agent`, `test_integrations` (with a local HTTP server standing in for other systems),
`test_workflows`, `test_audit` (every write route of the API is exercised and must leave an audit entry),
`test_modules`, `test_cli`.
