<p align="center"><img src="assets/banner.svg" alt="EnterpriseOS: The Operating System for Intelligent Enterprises" width="100%"></p>

[![CI](https://github.com/iamsammy-ak/enterpriseos/actions/workflows/ci.yml/badge.svg)](https://github.com/iamsammy-ak/enterpriseos/actions/workflows/ci.yml)

# EnterpriseOS

EnterpriseOS is an ERP in which one agent can operate every module (Finance, HR, Procurement, Operations,
Projects, Sales, Documents, Integrations, Workflows and Approvals) while being bound by exactly the same
permissions and approval rules as the person using it. You can ask "Create a purchase order for 10 laptops" and the
agent will find the best quotation, show you what it would write, wait for your confirmation, create the order and
send it to the right approver. It will not approve it for you, it will not show an employee the payroll, and it will
not claim that a supplier system was updated when nothing was connected.

It runs on one machine with no account and no API key: a deterministic engine recognises the request, typed tools
compute the answer from the records, and every step is written to an audit log. A language model can be connected
later to plan and to phrase replies; the tools still execute in code under the user's permissions.

The repository ships with a demo company, NovaTech Solutions (120 employees, a year of invoices, orders, payroll,
projects and approvals), so that every screen and every request has real data behind it.

## Screenshots

All screenshots are from the bundled demo company with no language model connected.

| The agent previews a purchase order before anything is executed | The approver decides in the Approval Center |
|---|---|
| ![Action preview in the agent workspace](assets/screenshots/agent-preview.png) | ![Approval Center](assets/screenshots/approvals.png) |

| Executive Dashboard | Finance |
|---|---|
| ![Executive Dashboard](assets/screenshots/dashboard.png) | ![Finance module](assets/screenshots/finance.png) |

| Workflow Automation | Audit Logs |
|---|---|
| ![Workflow Automation](assets/screenshots/workflows.png) | ![Audit Logs](assets/screenshots/audit.png) |

Integrations state plainly what is connected, simulated or not connected:

![Integrations](assets/screenshots/integrations.png)

## What is real and what is simulated

| Area | Status |
| --- | --- |
| Finance, HR, Procurement, Projects, Sales, Documents, Approvals, Audit, Administration | Real: SQLite records, double-entry ledger, server-side permission checks, approval chains, exports. |
| Agent | Real: 65 typed tools, action previews with bound confirmations, result verification, audit trail. Deterministic by default; a model is optional. |
| Workflow engine | Real: 7 templates and a node editor; steps call the same services; approval steps pause and resume. |
| Web app | Real: every figure, label and agent reply on screen comes from the API. The interface holds no demo data of its own and shows success only after the server confirms it. |
| File import (.xlsx, .csv), published Google Sheet (CSV link), REST pull | Real: mapping, validation, idempotent import, undo. |
| Webhooks (in and out), n8n, Zapier | Real: signed deliveries with a log; "connected" only after a real 2xx. |
| CompanyBrain knowledge layer | Real client: health check and question answering against a running CompanyBrain. Not connected by default. |
| Outlook, SharePoint, Teams, Google Drive, SAP, Dynamics 365, Oracle ERP, Workday, BambooHR, Salesforce, HubSpot, PostgreSQL, MySQL, SQL Server | **Not implemented.** Each card says exactly what a real connection needs and never shows "connected". A demo simulator loads a small fixture, clearly tagged "Simulated" and removable in one click. |
| Payroll | Simulated calculation for the demo company (gross, employer cost, net); not a payroll engine. |
| Payments | Internal records only. No bank transfer is ever executed. |
| Scheduled synchronisation | The frequency is stored and shown; synchronisation runs on demand only. |
| Sign-in | Demo sign-in without passwords (see Security). |
| Demo company | Generated data. Any resemblance to real companies is coincidental. |

## Quick start

```bash
git clone https://github.com/iamsammy-ak/enterpriseos
cd enterpriseos
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e .
enterpriseos serve                               # http://127.0.0.1:8800
```

Python 3.10 or newer. The first start creates the data folder (`~/.enterpriseos`, or `$ENTERPRISEOS_HOME`) and seeds
the demo company relative to today's date, so "this month" and "this quarter" always have data.

The web app is already built into the package (`src/enterpriseos/web`), so Node.js is not needed to run it. Open
the address above, choose a demo user and start with the dashboard or with the agent.

Other commands:

```bash
enterpriseos demo                 # a short walkthrough in the terminal, offline
enterpriseos reset-demo           # delete the data and seed the demo company again
enterpriseos eval router          # run the recogniser over the labelled development set
enterpriseos docs                 # regenerate docs/API.md and docs/AGENT.md from the code
```

<p align="center"><img src="assets/demo.svg" alt="Terminal walkthrough: answers, a refusal, a purchase order that waits for approval, the audit trail" width="90%"></p>

## Demo users

Sign in as any of them from the sign-in screen (or `POST /api/auth/login {"user_id": ...}`) to see what each role
can and cannot do.

| User | Role | Sees and does |
| --- | --- | --- |
| Elena Marchetti (`usr_elena_marchetti`) | Executive | Everything except administration; decides escalated approvals. |
| Sofia Ricci (`usr_sofia_ricci`) | Finance Manager | Finance, budgets, payments; approves expenses and large orders. |
| Hannah Vogel (`usr_hannah_vogel`) | HR Manager | Employees, salaries, payroll, leave, recruitment. |
| Luca Ferraro (`usr_luca_ferraro`) | Procurement Manager | Suppliers, quotations, orders; approves and issues purchase orders. |
| Javier Morales (`usr_javier_morales`) | Department Manager (Sales) | His department's people, spending and projects; the sales pipeline. |
| Alessandro Russo (`usr_alessandro_russo`) | Department Manager (Engineering) | His department's people, leave approvals, projects. |
| Stefan Novak (`usr_stefan_novak`) | Employee (Procurement buyer) | Prepares purchase orders; cannot approve or issue them. |
| Tom Becker (`usr_tom_becker`) | Employee | Own leave, expenses, tasks, requisitions. No finance, payroll or other people's records. |
| Marco Bellini (`usr_marco_bellini`) | Administrator | Users, roles, policies, integrations, workflows, audit. Deliberately no access to finance, salaries or approvals. |

## Feature tour

- **Dashboard.** KPIs, revenue against expenses, department performance, alerts and insights such as "Procurement
  expenditure increased by 12%" or "Finance has 5 overdue supplier invoices". Every figure is computed from the
  records on request; a role sees only the widgets it is allowed to see.
- **Agent.** Ask in plain language. Each reply shows the nine stages it went through (intent, context,
  permission, plan, tools, execution, verification, audit, response), the result as tables, charts, records or
  reports, and for anything that changes data an action preview that waits for confirmation. Unknown requests are
  declined. See [`docs/AGENT.md`](docs/AGENT.md).
- **Finance.** Receivables and payables with computed overdue status, ageing, payments, expenses, budgets against
  actuals, a double-entry ledger, a management report.
- **HR.** Directory with per-field privacy, leave with balances and approval, attendance, recruitment pipeline,
  onboarding checklists, payroll runs and payslips.
- **Procurement.** Suppliers with delivery performance, quotation comparison with an explained score,
  requisitions, purchase orders through approval to issue, deliveries, spend analysis.
- **Operations, Projects, Sales, Documents.** Delayed projects and bottlenecks, tasks, resource allocation, a
  weekly report; customers and pipeline; documents with text extraction, classification and access by class.
- **Approvals.** Policies with amount bands; chains with escalation; nobody approves their own request; the
  database itself refuses a record that is marked approved without an approved request.
- **Integration Hub.** 21 cards with honest statuses, the import flow with mapping, validation and undo, webhook
  subscriptions with a delivery log.
- **Workflows.** Invoice processing, onboarding, purchase approval, expense approval, monthly reporting, supplier
  evaluation and leave management as editable graphs, with a run history that records each step and each error.
- **Audit log.** Who did what through which channel, including every refusal, in a hash chain that can be
  verified.
- **Administration.** Users and roles, the permission matrix, how much the agent may do without asking, the
  optional model.

### The web app

One shell around every module: a sidebar with the company selector and the fourteen sections, a search and command
palette (Ctrl+K), notifications, and an "Ask agent" panel that opens beside any page and knows which page or record
you are looking at. It works from a 1440px desktop down to a 390px phone.

A few rules the interface follows everywhere:

- **The server decides.** Permissions from `/api/auth/me` are used only to hide or lock controls. A section your
  role cannot open is shown locked with the permission it needs, and a refused request renders "You don't have
  access to this" with the missing permission instead of an empty page.
- **Nothing is confirmed early.** A form reports what actually happened (executed, auto-approved, submitted for
  approval or saved as a draft) from the server's answer. In the agent, an action preview has to be confirmed, and
  a request that needs approval stays "awaiting approval" until somebody else decides it in the Approval Center.
- **Simulated is always labelled.** A simulator card can never look connected, and records loaded by a simulator
  carry a "Simulated" badge in every list, drawer, sync log and agent reply until they are removed.
- **Keys are write-only.** The model settings form never displays a stored key, only that one exists.

The import wizard walks through upload, sheet and record type, column mapping, validation and import, and every
import can be undone. The workflow editor is a node canvas: start from a template, add steps from the palette, edit
a step in the inspector, validate, save, run, and read the step-by-step timeline of each run.

## Architecture

```mermaid
flowchart LR
    U[User] --> W[Web app]
    W -->|session cookie| A[API routers]
    A --> S[Service layer<br/>rules, permissions, approvals, audit]
    G[Agent<br/>recognise, plan, preview, verify] --> S
    F[Workflow engine] --> S
    I[Imports and inbound webhooks] --> S
    S --> D[(SQLite)]
    S -->|signed events| O[Outbound webhooks]
    M[Optional model<br/>plans and phrases only] -.-> G
```

Every caller reaches the data through the service layer as a `Principal` built from the session. That is why the
agent cannot do more than its user: it has no other way in. Details in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md); every endpoint with its permission and shapes in
[`docs/API.md`](docs/API.md) (also live at `/docs`).

Stack: Python, FastAPI, SQLite (standard library driver, no ORM), Pydantic. The web app is React 18 and TypeScript
built with Vite, with Tailwind CSS, TanStack Query for server state, Recharts for charts and React Flow for the
workflow editor. Fonts and scripts are bundled; nothing is loaded from a CDN at run time.

## Connecting a model (optional)

Without a model the header reads "Deterministic engine: no language model connected", and everything works.
To connect one, sign in as the administrator and open Administration, AI model (or set `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` or `OLLAMA_HOST`; see `.env.example`). The key is stored
in the data folder, never in the database, and the API never returns it.

A connected model does two things: it proposes which tools to call with which arguments (validated against the
tools the signed-in user is allowed to use), and it phrases the reply. Tools still run in code. If the model's
wording contains a number or a record number that is not in the tool results, the wording is discarded and the
deterministic text is shown. If the model fails, the deterministic engine answers.

The model path is tested with a scripted fake provider only. It has not been evaluated against a live model in
this repository.

## Security model

- The server binds to `127.0.0.1`. It checks the `Host` header and refuses state-changing requests from other
  origins.
- **Demo sign-in has no passwords.** Anyone who can reach the port can sign in as any demo user. It exists so
  that one person can show what each role sees. A deployment would use SSO/OIDC and map the identity to a user;
  the permission model does not depend on how the session was established.
- Permissions are checked in the service layer on every call and scoped in SQL. Refusals are audited.
- Segregation of duties: the administrator cannot hold approval, salary, payroll or finance permissions.
- Approval rules are enforced in the service layer and again by database triggers.
- Secrets live in `credentials.json` in the data folder (file mode 600 where the platform supports it).
- Uploads are size-capped, restricted by extension and stored under generated names.
- Outbound requests made by connectors use http/https only, with a timeout and a response size cap.

## Limitations

- A prototype for one machine. SQLite, one process, no horizontal scaling, no backup tooling.
- No real authentication. Do not expose the port to a network you do not trust.
- Fourteen of the 21 integrations are stubs with simulators (see the table above).
- The deterministic recogniser understands the wording its rules cover, and declines the rest. How well that
  works is measured with `enterpriseos eval router`, which reports a wrong tool and a declined request
  separately because they are different failures (results in `evals/results/`):
  - Development sets (the rules were tuned on them, so they show coverage, not generalisation):
    `router_dev` 197 of 197; `router_dev2` 75 of 78 and `router_dev3` 61 of 62, with the remaining misses all
    declined and none routed to a wrong tool. `router_dev2` and `router_dev3` were each scored once before any
    tuning on them: 56 of 78 (7 to a wrong tool, 1 out-of-scope request acted on) and 51 of 62 (1 to a wrong
    tool, 2 out-of-scope requests acted on).
  - First independent set (`router_heldout1`, 90 phrasings written without access to the rules): 72 of 90
    (80.0%) before the fixes, with 10 requests routed to a wrong tool, 7 declined and 1 out-of-scope request
    acted on. After the fixes it scores 90 of 90, but the rules were changed in response to its misses, so it has
    now been seen and no longer counts as held-out.
  - Second independent set (`evals/router_heldout2.jsonl`, 80 phrasings, written after the fixes and scored once,
    with no rule changed afterwards): 70 of 80 (87.5%). Of the 72 valid requests, 62 went to the right tool, 8 were
    declined and 2 went to a wrong tool (both read-only lists); all 8 out-of-scope requests were declined. This is
    the figure to quote for wording the rules have never seen.
  Expect unseen wording to be declined more often than the development scores suggest. A declined request gets
  the closest capabilities as suggestions; the design prefers that to acting on a guess.
- One request maps to at most three tools; there is no multi-turn planning beyond a clarifying question.
- Payroll and taxes are simplified. VAT is a single rate per company. One currency.
- Document extraction reads text PDFs, DOCX and plain text; there is no OCR.

## Roadmap

- OIDC sign-in and per-user API tokens.
- Real OAuth connectors, starting with Microsoft 365 and Salesforce.
- Scheduled synchronisation and retries with backoff for webhook deliveries.
- A held-out evaluation set for the recogniser and an evaluation of the model path.
- Multi-currency and configurable tax rules.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest -q
```

The tests run offline against temporary data folders with a pinned date.

The web app lives in `frontend/` (Node.js 20 or newer):

```bash
cd frontend
npm ci
npm run dev          # http://localhost:5183, proxies /api to a server running on port 8800
npm run typecheck
npm test             # component and flow tests (Vitest, Testing Library) against a stubbed fetch
npm run build        # type-checks, then writes the production build to ../src/enterpriseos/web
```

The built folder is committed so that `pip install` gives a working application. Rebuild it after changing anything
under `frontend/src`. `npm run types` regenerates the API types from a running server's OpenAPI document.

## Trademarks

SAP, Microsoft Dynamics 365, Excel, Outlook, SharePoint, Teams, Oracle, Workday, BambooHR, Salesforce, HubSpot,
Google Sheets, Google Drive, PostgreSQL, MySQL, SQL Server, n8n and Zapier are trademarks of their respective
owners. EnterpriseOS is an independent project. It is not affiliated with, endorsed by or sponsored by any of
them, and it uses their names only to describe what an integration would connect to. No third-party logos are
used.

MIT © 2026 Abhishek Kumar
