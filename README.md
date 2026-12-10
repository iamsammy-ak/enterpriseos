<p align="center"><img src="assets/banner.svg" alt="EnterpriseOS: The Operating System for Intelligent Enterprises" width="100%"></p>

<h1 align="center">EnterpriseOS</h1>

<p align="center">
  <b>An ERP you can talk to.</b><br>
  One agent operates Finance, HR, Procurement, Projects and every other module,<br>
  bound by exactly the same permissions and approval rules as the person using it.
</p>

<p align="center">
  <a href="https://github.com/iamsammy-ak/enterpriseos/actions/workflows/ci.yml"><img src="https://github.com/iamsammy-ak/enterpriseos/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React_18-20232A?logo=react&logoColor=61DAFB" alt="React 18">
  <img src="https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/API_key-not_needed-7C3AED" alt="No API key needed">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license">
</p>

<p align="center">
  <a href="#what-it-does">What it does</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#a-tour-in-pictures">Tour</a> ·
  <a href="#how-the-agent-stays-safe">Safety</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#measured-not-claimed">Measurements</a> ·
  <a href="#honest-status">Honest status</a>
</p>

<p align="center"><img src="assets/screenshots/agent-preview.png" alt="The agent previews a purchase order and waits for confirmation" width="92%"></p>

## What it does

You type **"Create a purchase order for 10 laptops."** The agent finds the best valid quotation, shows you exactly
what it would write, waits for your confirmation, creates the order and sends it to the right approver.

It will **not** approve the order for you. It will **not** show an employee the payroll. And it will **not** claim
that a supplier system was updated when nothing is connected.

```mermaid
sequenceDiagram
    autonumber
    actor S as Stefan, buyer
    participant A as Agent
    participant P as Service layer
    actor L as Luca, Procurement Manager
    S->>A: Create a purchase order for 10 laptops
    A->>P: Read quotations with Stefan's permissions
    A-->>S: Preview with supplier, total and approver. Nothing executed yet
    S->>A: Confirm
    A->>P: Create the order and open an approval request
    P-->>L: Request waiting in the Approval Center
    L->>P: Approve
    P-->>S: Order approved and ready to issue
```

Three things make this more than a chat window on top of a database:

| What sets it apart | How |
|---|---|
| **It runs with no account and no API key** | A deterministic engine recognises the request, typed tools compute the answer from the records, and the header says "Deterministic engine: no language model connected". A model can be connected later to plan and to phrase replies; the tools still execute in code. |
| **The agent has no back door** | Screens, agent, workflows and imports all reach the data through one service layer, as the signed-in person. The agent cannot do more than its user because it has no other way in. |
| **Every screen has real data behind it** | The repository ships a demo company, NovaTech Solutions: 120 employees and a year of invoices, orders, payroll, projects and approvals, seeded relative to today's date. |

### At a glance

| 12 business modules | 65 typed agent tools | 207 API operations | 7 workflow templates | 21 integration cards | 269 + 144 tests |
|:---:|:---:|:---:|:---:|:---:|:---:|
| one shell, one search | each with a risk tier | documented in [`docs/API.md`](docs/API.md) | editable in a node editor | each with an honest status | backend + web app, run in CI |

## Quick start

```bash
git clone https://github.com/iamsammy-ak/enterpriseos
cd enterpriseos
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e .
enterpriseos serve                               # http://127.0.0.1:8800
```

Python 3.10 or newer. The web app is already built into the package, so Node.js is not needed. Open the address,
choose a demo user and start with the dashboard or with the agent. The first start creates the data folder
(`~/.enterpriseos`, or `$ENTERPRISEOS_HOME`) and seeds the demo company, so "this month" and "this quarter" always
have data.

```bash
enterpriseos demo                 # a short walkthrough in the terminal, offline
enterpriseos reset-demo           # delete the data and seed the demo company again
enterpriseos eval router          # run the recogniser over a labelled question set
enterpriseos docs                 # regenerate docs/API.md and docs/AGENT.md from the code
```

<p align="center"><img src="assets/demo.svg" alt="Terminal walkthrough: answers, a refusal, a purchase order that waits for approval, the audit trail" width="90%"></p>

### Things to try

| Sign in as | Ask the agent | What happens |
|---|---|---|
| Sofia Ricci, Finance Manager | "Show unpaid invoices from the last 30 days" | A table computed from the ledger, with the stages it went through. |
| Sofia Ricci | "Which departments are over budget?" | Budget against actuals for the quarter. |
| Tom Becker, Employee | "Show payroll for the engineering department" | A refusal that names the missing permission. The refusal is audited. |
| Stefan Novak, buyer | "Create a purchase order for 10 laptops" | Preview, confirmation, then "awaiting approval". Stefan has no approve button. |
| Luca Ferraro, Procurement Manager | open **Approvals** | The request, the policy rule that routed it, and Approve / Reject. |

<details>
<summary><b>All nine demo users and what each may do</b></summary>

<br>

Sign in as any of them from the sign-in screen (or `POST /api/auth/login {"user_id": ...}`).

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

</details>

## A tour in pictures

All screenshots are from the bundled demo company with no language model connected.

<table>
  <tr>
    <td width="50%"><img src="assets/screenshots/dashboard.png" alt="Executive Dashboard"><br><sub><b>Executive Dashboard.</b> Every figure is computed from the records on request; a role sees only the widgets it may see.</sub></td>
    <td width="50%"><img src="assets/screenshots/approvals.png" alt="Approval Center"><br><sub><b>Approval Center.</b> The policy rule that applied, the chain of approvers, and the decision. Nobody approves their own request.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="assets/screenshots/finance.png" alt="Finance module"><br><sub><b>Finance.</b> Receivables, payables, expenses, budgets against actuals and a double-entry ledger.</sub></td>
    <td width="50%"><img src="assets/screenshots/workflows.png" alt="Workflow Automation"><br><sub><b>Workflow Automation.</b> Seven templates as editable graphs, with a run history for every step and error.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="assets/screenshots/audit.png" alt="Audit Logs"><br><sub><b>Audit Logs.</b> Who did what through which channel, including every refusal, in a hash chain that can be verified.</sub></td>
    <td width="50%"><img src="assets/screenshots/integrations.png" alt="Integrations"><br><sub><b>Integrations.</b> Each card says exactly what works: a real connection, a labelled simulator, or nothing yet.</sub></td>
  </tr>
</table>

### The modules

| Module | What is in it |
|---|---|
| **Dashboard** | KPIs, revenue against expenses, department performance, alerts, and insights such as "Finance has 5 overdue supplier invoices", each computed from the records. |
| **Universal AI Agent** | Plain-language requests. Each reply shows its nine stages, the result as tables, charts, records or reports, and an action preview for anything that changes data. Unknown requests are declined. See [`docs/AGENT.md`](docs/AGENT.md). |
| **Finance** | Receivables and payables with computed overdue status, ageing, payments, expenses, budgets against actuals, a double-entry ledger, a management report. |
| **Human Resources** | Directory with per-field privacy, leave with balances and approval, attendance, recruitment pipeline, onboarding checklists, payroll runs and payslips. |
| **Procurement** | Suppliers with delivery performance, quotation comparison with an explained score, requisitions, purchase orders through approval to issue, deliveries, spend analysis. |
| **Operations and Projects** | Delayed projects and bottlenecks, tasks, resource allocation, a weekly report. |
| **Sales & CRM** | Customers and the pipeline. |
| **Documents** | Text extraction, classification, and access by class. |
| **Integrations** | 21 cards with honest statuses, a file import wizard with mapping, validation and undo, webhook subscriptions with a delivery log. |
| **Workflow Automation** | Invoice processing, onboarding, purchase approval, expense approval, monthly reporting, supplier evaluation and leave management as editable graphs. |
| **Approvals** | Policies with amount bands; chains with escalation; the database itself refuses a record marked approved without an approved request. |
| **Audit Logs and Administration** | The verifiable log; users and roles, the permission matrix, how much the agent may do without asking, the optional model. |

One shell wraps every module: a sidebar with the company selector, a search and command palette (Ctrl+K),
notifications, and an "Ask agent" panel that opens beside any page and knows which page or record you are looking
at. It works from a 1440px desktop down to a 390px phone.

## How the agent stays safe

Every request passes nine recorded stages: **intent, context, permission, plan, tool selection, execution,
verification, audit, response**. Each of the 65 tools has a risk tier that decides how much it may do on its own.

| Tier | Examples | What the agent does |
|---|---|---|
| **Read** (47 tools) | Queries and reports | Runs immediately, if the user holds the permission. |
| **Low** (6 tools) | A draft requisition, your own leave request, a task | Executes and reports. |
| **Medium** (7 tools) | Submit a requisition, create an invoice, record an expense, import data, run a workflow | Shows an action preview and waits for your confirmation, bound to exactly the values shown. |
| **High** (5 tools) | Purchase orders, payments, budget changes, approval decisions | Always a confirmation **and** the approval chain from the policy. Not configurable. The agent never approves on behalf of the requester. |

Rules the interface follows everywhere:

- **The server decides.** Permissions are used in the browser only to hide or lock controls. A refused request
  renders "You don't have access to this" with the missing permission instead of an empty page.
- **Nothing is confirmed early.** A form reports what actually happened (executed, auto-approved, submitted for
  approval or saved as a draft) from the server's answer.
- **Simulated is always labelled.** A simulator card can never look connected, and records loaded by a simulator
  carry a "Simulated" badge in every list, drawer, sync log and agent reply until they are removed.
- **Keys are write-only.** The model settings form never displays a stored key, only that one exists.

<details>
<summary><b>Security model in full</b></summary>

<br>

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

</details>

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

Every caller reaches the data through the service layer as a `Principal` built from the session. Details are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md); every endpoint with its permission and shapes is in
[`docs/API.md`](docs/API.md) (also live at `/docs`); every tool is in [`docs/AGENT.md`](docs/AGENT.md).

| Layer | Built with |
|---|---|
| Backend | Python, FastAPI, SQLite (standard library driver, no ORM), Pydantic |
| Web app | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Recharts, React Flow |
| Delivery | One process serves the API and the built web app. Fonts and scripts are bundled; nothing is loaded from a CDN at run time. |

### Connecting a model (optional)

Sign in as the administrator and open **Administration, AI model**, or set `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
`GEMINI_API_KEY`, `OPENROUTER_API_KEY` or `OLLAMA_HOST` (see `.env.example`). The key is stored in the data folder,
never in the database, and the API never returns it.

A connected model does two things: it proposes which tools to call with which arguments (validated against the
tools the signed-in user is allowed to use), and it phrases the reply. Tools still run in code. If the model's
wording contains a number or a record number that is not in the tool results, the wording is discarded and the
deterministic text is shown. If the model fails, the deterministic engine answers.

> [!NOTE]
> The model path is tested with a scripted fake provider only. It has not been evaluated against a live model in
> this repository.

### The knowledge layer

EnterpriseOS knows how to execute company operations. Its sister project,
[CompanyBrain](https://github.com/iamsammy-ak/companybrain), knows how the company works: documents, decisions and
meetings, answered with citations. The CompanyBrain card in Integrations is a real client that calls a running
CompanyBrain with the permissions of the person asking. It is not connected by default and has been tested against
a stand-in server only.

## Measured, not claimed

With no model connected, the deterministic recogniser understands the wording its rules cover and declines the
rest. `enterpriseos eval router` measures that, and reports a wrong tool and a declined request separately because
they are different failures.

| Question set | Result | What it tells you |
|---|---|---|
| Development set, 197 phrasings | 197 of 197 | Coverage only. The rules were tuned on it. |
| First independent set, 90 phrasings written without access to the rules | 72 of 90 (80.0%) at first | 10 went to a wrong tool, 7 were declined, 1 out-of-scope request was acted on. The causes were fixed and it now scores 90 of 90, but it has been seen, so it no longer counts. |
| **Second independent set, 80 phrasings, scored once, nothing changed afterwards** | **70 of 80 (87.5%)** | **The figure to quote for wording the rules have never seen.** Of 72 valid requests, 62 went to the right tool, 8 were declined and 2 went to a wrong tool (both read-only lists). All 8 out-of-scope requests were declined. |

Expect unseen wording to be declined more often than the development scores suggest. A declined request gets the
closest capabilities as suggestions; the design prefers that to acting on a guess. Question sets are in `evals/`
and every result is in `evals/results/`.

<details>
<summary><b>The other development sets</b></summary>

<br>

`router_dev2` scores 75 of 78 and `router_dev3` 61 of 62, with the remaining misses all declined and none routed
to a wrong tool. Each was scored once before any tuning on it: 56 of 78 (7 to a wrong tool, 1 out-of-scope request
acted on) and 51 of 62 (1 to a wrong tool, 2 out-of-scope requests acted on).

</details>

## Honest status

> [!IMPORTANT]
> This is a prototype for one machine, with demo sign-in and no passwords. Do not expose the port to a network you
> do not trust.

<details open>
<summary><b>What is real and what is simulated</b></summary>

<br>

| Area | Status |
| --- | --- |
| Finance, HR, Procurement, Projects, Sales, Documents, Approvals, Audit, Administration | **Real.** SQLite records, double-entry ledger, server-side permission checks, approval chains, exports. |
| Agent | **Real.** 65 typed tools, action previews with bound confirmations, result verification, audit trail. Deterministic by default; a model is optional. |
| Workflow engine | **Real.** 7 templates and a node editor; steps call the same services; approval steps pause and resume. |
| Web app | **Real.** Every figure, label and agent reply on screen comes from the API. The interface holds no demo data of its own and shows success only after the server confirms it. |
| File import (.xlsx, .csv), published Google Sheet (CSV link), REST pull | **Real.** Mapping, validation, idempotent import, undo. |
| Webhooks (in and out), n8n, Zapier | **Real.** Signed deliveries with a log; "connected" only after a real 2xx. |
| CompanyBrain knowledge layer | **Real client.** Health check and question answering against a running CompanyBrain. Not connected by default. |
| Outlook, SharePoint, Teams, Google Drive, SAP, Dynamics 365, Oracle ERP, Workday, BambooHR, Salesforce, HubSpot, PostgreSQL, MySQL, SQL Server | **Not implemented.** Each card says exactly what a real connection needs and never shows "connected". A demo simulator loads a small fixture, clearly tagged "Simulated" and removable in one click. |
| Payroll | **Simulated** calculation for the demo company (gross, employer cost, net); not a payroll engine. |
| Payments | Internal records only. No bank transfer is ever executed. |
| Scheduled synchronisation | The frequency is stored and shown; synchronisation runs on demand only. |
| Sign-in | Demo sign-in without passwords. |
| Demo company | Fictional data. Any resemblance to real companies is coincidental. |

</details>

<details>
<summary><b>Limitations</b></summary>

<br>

- A prototype for one machine. SQLite, one process, no horizontal scaling, no backup tooling.
- No real authentication.
- Fourteen of the 21 integrations are stubs with simulators (see the table above).
- One request maps to at most three tools; there is no multi-turn planning beyond a clarifying question.
- Lists refresh after your own change, on window focus and on navigation. Another person's approval appears when
  the page or conversation is opened again; there are no live updates.
- Workflows run synchronously, and outbound webhook deliveries are not retried automatically.
- Payroll and taxes are simplified. VAT is a single rate per company. One currency.
- Document extraction reads text PDFs, DOCX and plain text; there is no OCR.

</details>

<details>
<summary><b>Roadmap</b></summary>

<br>

- OIDC sign-in and per-user API tokens.
- Real OAuth connectors, starting with Microsoft 365 and Salesforce.
- Scheduled synchronisation and retries with backoff for webhook deliveries.
- An evaluation of the model path against a live model, and a fresh independent question set after every change
  to the recogniser.
- Multi-currency and configurable tax rules.

</details>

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

---

<p align="center">MIT © 2026 Abhishek Kumar</p>
