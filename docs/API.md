# EnterpriseOS API reference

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

## Routes (207)

### Session

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/health` | none (public) | Liveness, version and which engine answers the agent |
| GET | `/api/auth/users` | none (public) | Demo users that can sign in (no passwords: demo sign-in) |
| POST | `/api/auth/login` | none (public) | Sign in as a demo user; sets the signed HttpOnly session cookie |
| POST | `/api/auth/logout` | none (public) | Sign out |
| GET | `/api/auth/me` | signed in | The signed-in user, active company and permission keys |
| POST | `/api/auth/switch-company` | signed in | Make another company the session's active company (must be a member) |
| GET | `/api/companies` | signed in | Companies the user belongs to |
| POST | `/api/companies` | signed in | Create an empty company; the caller becomes its Administrator |
| GET | `/api/company` | signed in | Profile of the active company with its departments |
| PATCH | `/api/company` | admin.manage | Update the company profile |
| GET | `/api/meta` | signed in | Enumerations and reference lists for filters and forms |

### Dashboard

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/dashboard` | signed in | Executive dashboard: KPIs, charts, alerts, activity and insights |
| GET | `/api/dashboard/insights` | signed in | Rule-computed insights the caller may see, each with its numbers and a drill-down link |
| GET | `/api/attention` | signed in | What needs the caller's attention (approvals, own tasks, role-specific queues) |
| GET | `/api/search` | signed in | Global search across records (command palette) |
| GET | `/api/notifications` | signed in | The caller's notifications |
| POST | `/api/notifications/read-all` | signed in | Mark all own notifications as read |
| POST | `/api/notifications/{notification_id}/read` | signed in | Mark one own notification as read |

### Analytics

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/analytics/recruitment-vs-budget` | finance.read or finance.dept.read (HR department) | Recruitment spend against the quarterly budget and its effect on HR and company budgets |
| GET | `/api/analytics/headcount-vs-revenue` | finance.read | Quarterly headcount growth against revenue growth |
| GET | `/api/analytics/supplier-risk` | procurement.read | Suppliers with overdue deliveries and outstanding invoices |
| GET | `/api/analytics/department-scorecards` | operations.read | One row per department across HR, finance, projects and approvals |

### Finance

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/finance/overview` | finance.read | Income, expenses, cash movements, open balances and the 12-month series |
| GET | `/api/finance/invoices` | finance.read or finance.ap_po.read (AP invoices linked to purchase orders only) | Invoices with filters, sorting and pagination |
| POST | `/api/finance/invoices` | finance.manage | Create an invoice (draft or sent) |
| GET | `/api/finance/invoices/export` | finance.read or finance.ap_po.read | Export invoices (same filters) as CSV or XLSX |
| GET | `/api/finance/invoices/{invoice_id}` | finance.read or finance.ap_po.read | One invoice with lines, payments and pending payment requests |
| PATCH | `/api/finance/invoices/{invoice_id}` | finance.manage | Edit a draft invoice |
| POST | `/api/finance/invoices/{invoice_id}/send` | finance.manage | Post a draft invoice (AR: sent, AP: recorded); it enters the ledger |
| POST | `/api/finance/invoices/{invoice_id}/void` | finance.manage | Void an invoice that has no payments |
| POST | `/api/finance/invoices/{invoice_id}/payments` | finance.manage | Record a payment (internal record only: no bank transfer is executed) |
| GET | `/api/finance/ageing` | finance.read or finance.ap_po.read | Open balances by age bucket and counterparty |
| GET | `/api/finance/expenses` | expenses.submit (own) or finance.dept.read (own department) or finance.read (all) | Expenses the caller may see |
| POST | `/api/finance/expenses` | expenses.submit | Record an expense and submit it |
| GET | `/api/finance/expenses/export` | expenses.submit or finance.dept.read or finance.read | Export expenses (same filters and scope) as CSV or XLSX |
| GET | `/api/finance/expenses/{expense_id}` | expenses.submit (own) or finance.dept.read or finance.read | One expense with its approval request |
| POST | `/api/finance/expenses/{expense_id}/reimburse` | finance.manage | Mark an approved expense as reimbursed (internal record only) |
| GET | `/api/finance/budgets` | finance.read or finance.dept.read (own department) | Budget lines with actual spend |
| POST | `/api/finance/budgets` | finance.manage | Create or change a budget line (goes to approval) |
| GET | `/api/finance/budgets/export` | finance.read or finance.dept.read | Export budget lines as CSV or XLSX |
| GET | `/api/finance/budget-vs-actual` | finance.read or finance.dept.read (own department) | Budget against actual spend for one quarter, by department and line |
| GET | `/api/finance/ledger` | finance.read | General ledger entries (double entry) |
| GET | `/api/finance/ledger/export` | finance.read | Export ledger entries as CSV or XLSX |
| GET | `/api/finance/ledger/accounts` | finance.read | General ledger overview: movement and balance per account |
| GET | `/api/finance/department-spending` | finance.read or finance.dept.read (own department) | Operating spend per department and category |
| GET | `/api/finance/reports/financial` | finance.read | Management report: P&L, variance, budget vs actual, ageing. `format=md\|xlsx` downloads it. |

### HR

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/hr/employees` | directory.read | Employee directory (never contains salary or personal data) |
| POST | `/api/hr/employees` | hr.manage | Add an employee (a hire); starts onboarding workflows |
| GET | `/api/hr/employees/export` | directory.read | Export the directory as CSV or XLSX (directory fields only) |
| GET | `/api/hr/employees/{employee_id}` | directory.read | Employee profile filtered to what the caller may see |
| POST | `/api/hr/employees/{employee_id}/salary-change` | hr.manage | Propose a salary change (goes to approval) |
| POST | `/api/hr/employees/{employee_id}/change` | hr.manage | Propose a change to title, department, manager, location or employment type |
| GET | `/api/hr/organisation` | directory.read | Departments, heads, headcount and the reporting tree |
| GET | `/api/hr/headcount` | directory.read | Headcount by department and location; joiners and leavers per quarter |
| GET | `/api/hr/joiners` | directory.read | Employees who joined in a period |
| GET | `/api/hr/leave` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Leave requests |
| POST | `/api/hr/leave` | hr.self | Request leave |
| GET | `/api/hr/leave/export` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Export leave requests (same scope) as CSV or XLSX |
| GET | `/api/hr/leave/on-leave` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Who is on approved leave on a day (default today), within the caller's scope |
| GET | `/api/hr/leave/balance` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Annual leave balance (own by default) |
| GET | `/api/hr/leave/{leave_id}` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | One leave request with its approval request |
| GET | `/api/hr/attendance` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Attendance records (last 90 days are kept) |
| GET | `/api/hr/attendance/export` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Export attendance (same scope) as CSV or XLSX |
| GET | `/api/hr/attendance/report` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Attendance summary per employee and department (default: this month) |
| GET | `/api/hr/recruitment/openings` | hr.records.read or hr.team.read (own department) | Job openings with candidate counts per stage |
| GET | `/api/hr/recruitment/candidates` | hr.records.read | Candidates |
| GET | `/api/hr/recruitment/pipeline` | hr.records.read or hr.team.read (own department) | Recruitment pipeline: openings and candidates by stage |
| POST | `/api/hr/recruitment/candidates/{candidate_id}/move` | hr.manage | Move a candidate to another stage |
| GET | `/api/hr/payroll/runs` | payroll.read | Payroll runs (simulated administrative records; nothing is paid) |
| POST | `/api/hr/payroll/runs` | payroll.manage | Prepare a draft payroll run for a month (a record only) |
| GET | `/api/hr/payroll/runs/{run_id}` | payroll.read | One payroll run with totals by department |
| GET | `/api/hr/payroll/summary` | payroll.read | Payroll totals by month and department |
| GET | `/api/hr/payroll/my-payslips` | hr.self | The caller's own payslips |
| GET | `/api/hr/onboarding` | hr.self (own) or hr.team.read (own department) or hr.records.read (all) | Onboarding checklists of recent joiners |
| POST | `/api/hr/onboarding/tasks/{task_id}/complete` | hr.manage, the employee's department manager, or the employee | Mark an onboarding task done (or reopen it) |
| POST | `/api/hr/onboarding/{employee_id}` | hr.manage | Create the standard onboarding checklist for an employee |

### Procurement

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/procurement/overview` | procurement.read | Counts by status, overdue deliveries, spend this quarter, contracts expiring |
| GET | `/api/procurement/catalog` | procurement.requisition | Catalogue items that can be requested |
| GET | `/api/procurement/suppliers` | procurement.read | Supplier directory with delivery performance |
| POST | `/api/procurement/suppliers` | procurement.manage | Add a supplier |
| GET | `/api/procurement/suppliers/export` | procurement.read | Export suppliers as CSV or XLSX |
| GET | `/api/procurement/suppliers/performance` | procurement.read | Suppliers ranked from the weakest on-time delivery rate |
| GET | `/api/procurement/suppliers/{supplier_id}` | procurement.read | Supplier profile: performance, open orders, deliveries, spend, invoice exposure |
| GET | `/api/procurement/quotations` | procurement.read | Quotations |
| POST | `/api/procurement/quotations/compare` | procurement.read | Supplier comparison: price, delivery time, quality, payment terms, reliability (weighted) |
| GET | `/api/procurement/quotations/{quotation_id}` | procurement.read | One quotation with its lines |
| GET | `/api/procurement/requisitions` | procurement.requisition (own) or procurement.dept.read (own department) or procurement.read (all) | Purchase requisitions |
| POST | `/api/procurement/requisitions` | procurement.requisition | Create a draft requisition (nothing is ordered) |
| GET | `/api/procurement/requisitions/export` | procurement.requisition or procurement.read | Export requisitions (same scope) as CSV or XLSX |
| GET | `/api/procurement/requisitions/{requisition_id}` | procurement.requisition (own) or procurement.dept.read or procurement.read | One requisition with lines and approval request |
| POST | `/api/procurement/requisitions/{requisition_id}/submit` | procurement.requisition | Submit an own draft requisition |
| POST | `/api/procurement/requisitions/{requisition_id}/cancel` | procurement.requisition (requester) or procurement.manage | Cancel a draft or approved requisition |
| POST | `/api/procurement/requisitions/{requisition_id}/order` | procurement.manage or procurement.po.prepare (Procurement department only) | Turn an approved requisition into a draft purchase order |
| GET | `/api/procurement/purchase-orders` | procurement.read (all) or procurement.dept.read (own department) | Purchase orders |
| POST | `/api/procurement/purchase-orders` | procurement.manage or procurement.po.prepare (Procurement department only) | Create a draft purchase order (commits nothing) |
| GET | `/api/procurement/purchase-orders/export` | procurement.read or procurement.dept.read | Export purchase orders (same scope) as CSV or XLSX |
| POST | `/api/procurement/purchase-orders/from-quotation` | procurement.manage or procurement.po.prepare (Procurement department only) | Draft (and optionally submit) a purchase order from a quotation |
| GET | `/api/procurement/purchase-orders/{po_id}` | procurement.read or procurement.dept.read (own department) | One purchase order with lines, deliveries and approval chain |
| PATCH | `/api/procurement/purchase-orders/{po_id}` | procurement.manage or procurement.po.prepare | Edit a draft purchase order |
| POST | `/api/procurement/purchase-orders/{po_id}/submit` | procurement.manage or procurement.po.prepare | Submit a draft purchase order for approval |
| POST | `/api/procurement/purchase-orders/{po_id}/issue` | procurement.manage | Issue an approved purchase order (recorded internally; transmission is reported honestly) |
| POST | `/api/procurement/purchase-orders/{po_id}/cancel` | procurement.manage or procurement.po.prepare (Procurement department only) | Cancel a draft or approved purchase order |
| GET | `/api/procurement/deliveries` | procurement.read | Delivery tracking |
| GET | `/api/procurement/deliveries/export` | procurement.read | Export deliveries as CSV or XLSX |
| POST | `/api/procurement/deliveries/{delivery_id}/receive` | procurement.manage | Record that a delivery arrived |
| GET | `/api/procurement/spend` | procurement.read | Committed procurement spend by category, supplier, department and month |

### Projects

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/projects` | projects.read | Company project list with computed health and progress |
| GET | `/api/projects/allocations` | projects.read (own rows) or projects.read_all (everyone) | Resource allocation; people above 100% are flagged |
| GET | `/api/projects/{project_id}` | projects.read | One project with milestones, tasks and allocation |
| PATCH | `/api/projects/{project_id}` | projects.manage_dept | Post a project status update |
| GET | `/api/tasks` | projects.read (own tasks) or projects.read_all (all tasks) | Tasks |
| POST | `/api/tasks` | projects.read | Create a task |
| GET | `/api/tasks/export` | projects.read or projects.read_all | Export tasks (same scope) as CSV or XLSX |
| PATCH | `/api/tasks/{task_id}` | projects.read (own task: status) or projects.manage_dept (own department: all) | Update a task |

### Operations

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/operations/kpis` | operations.read | Operational KPIs: on-time delivery, overdue tasks, approval cycle time, project health |
| GET | `/api/operations/department-performance` | operations.read | Per-department headcount, projects, task discipline and budget use |
| GET | `/api/operations/bottlenecks` | operations.read | Where work is stuck right now |
| GET | `/api/operations/delayed-projects` | projects.read | Delayed and stale projects |
| GET | `/api/operations/weekly-report` | operations.read | Weekly operational report. `format=md\|xlsx` downloads it. |

### Sales

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/sales/customers` | sales.read or sales.manage (Sales department) | Customers with receivables |
| POST | `/api/sales/customers` | sales.manage | Add a customer |
| GET | `/api/sales/customers/export` | sales.read or sales.manage (Sales department) | Export customers as CSV or XLSX |
| GET | `/api/sales/customers/{customer_id}` | sales.read or sales.manage (Sales department) | Customer profile with deals and open invoices |
| GET | `/api/sales/deals` | sales.read or sales.manage (Sales department) | Deals |
| POST | `/api/sales/deals` | sales.manage | Create a deal |
| GET | `/api/sales/deals/export` | sales.read or sales.manage (Sales department) | Export deals as CSV or XLSX |
| POST | `/api/sales/deals/{deal_id}/move` | sales.manage | Move a deal to another stage |
| GET | `/api/sales/pipeline` | sales.read or sales.manage (Sales department) | Pipeline by stage, win rate and weighted value |
| GET | `/api/sales/forecast` | sales.read or sales.manage (Sales department) | Open deals by expected close month (weighted) |

### Documents

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/documents` | documents.read | Documents the caller may read; `q` searches titles and readable text |
| POST | `/api/documents` | documents.read | Upload a document (multipart; csv, xlsx, txt, md, pdf, docx, json; 25 MB) |
| GET | `/api/documents/{document_id}` | documents.read | Document metadata and text preview |
| PATCH | `/api/documents/{document_id}` | documents.manage | Change title, type, classification, department or linked record |
| DELETE | `/api/documents/{document_id}` | documents.manage | Delete a document |
| GET | `/api/documents/{document_id}/download` | documents.read | Download the original file |

### Approvals

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/approvals` | approvals.request (own requests) or approvals.decide (queues of own role) or approvals.read_all (everything) | Approval requests the caller may see |
| GET | `/api/approvals/export` | approvals.request or approvals.read_all | Export approval requests (same visibility) as CSV or XLSX |
| GET | `/api/approvals/counts` | signed in | Queue sizes for badges: visible by status, my queue, my pending requests |
| GET | `/api/approvals/policies` | signed in | Approval policy: rules by request type and amount band |
| POST | `/api/approvals/policies/{policy_id}/propose-change` | approvals.policies.manage | Propose a change to an approval rule |
| GET | `/api/approvals/{request_id}` | approvals.request or approvals.decide or approvals.read_all | One approval request with its step chain |
| POST | `/api/approvals/{request_id}/decide` | approvals.decide | Approve or reject the current step |
| POST | `/api/approvals/{request_id}/withdraw` | approvals.request | Withdraw an own pending request |

### Audit

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/audit` | audit.read_own or audit.read_dept or audit.read_finance / _hr / _procurement or audit.read_all | Audit log (append-only, hash-chained) |
| GET | `/api/audit/export` | audit.read_own or audit.read_dept or audit.read_finance / _hr / _procurement or audit.read_all | Export audit entries (same scope and filters) as CSV or XLSX |
| GET | `/api/audit/filters` | audit.read_own or audit.read_dept or audit.read_finance / _hr / _procurement or audit.read_all | Distinct users and modules for the filter controls |
| GET | `/api/audit/verify` | audit.verify | Recompute the hash chain and report the first entry that does not match |

### Administration

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/admin/users` | admin.manage | Users of the company with their roles |
| PATCH | `/api/admin/users/{user_id}` | admin.manage | Change a user's role |
| GET | `/api/admin/permissions` | admin.manage | Permission catalogue and the role matrix |
| PUT | `/api/admin/roles/{role}/permissions` | admin.manage | Replace a role's permissions |
| GET | `/api/admin/autonomy` | signed in | Agent autonomy per risk tier |
| PUT | `/api/admin/autonomy` | admin.manage | Change agent autonomy (low and medium tiers, confirmation lifetime) |
| GET | `/api/admin/system` | admin.manage | Version, data folder, reference date, record counts |
| POST | `/api/admin/reset-demo` | admin.manage | Rebuild the demo data around today's date |
| GET | `/api/settings/model` | signed in | Which engine answers the agent; never returns a key |
| PUT | `/api/settings/model` | admin.manage | Save a provider key and/or select the active model |
| DELETE | `/api/settings/model` | admin.manage | Remove a stored key (`provider`) or deselect the active model |
| POST | `/api/settings/model/test` | admin.manage | Test a provider and model with one small prompt |

### Integrations

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/integrations` | integrations.view | The integration marketplace: all 21 cards with status, grouped by category |
| GET | `/api/integrations/sync-runs` | integrations.view | Sync history across all integrations |
| GET | `/api/integrations/{key}` | integrations.view | One integration with its configuration fields, settings and recent sync runs |
| POST | `/api/integrations/{key}/connect` | integrations.manage | Save configuration and test the real connection |
| POST | `/api/integrations/{key}/simulate` | integrations.manage | Start the demo simulator (status `simulated`, never `connected`) |
| POST | `/api/integrations/{key}/sync` | integrations.manage or imports.* (real pulls) | Synchronise now: a simulator loads its fixture; a real pull stages rows for mapping |
| POST | `/api/integrations/{key}/disconnect` | integrations.manage | Disconnect or stop the simulator, removing simulated records |
| PATCH | `/api/integrations/{key}/settings` | integrations.manage | Data synchronisation settings: direction, frequency, record types |
| GET | `/api/integrations/{key}/sync-runs` | integrations.view | Sync history of one integration |

### Imports

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/imports/record-types` | integrations.view | What can be imported, with the fields of each record type |
| GET | `/api/imports` | imports.finance or imports.hr or imports.procurement | Import history |
| POST | `/api/imports` | imports.finance or imports.hr or imports.procurement | Upload a .xlsx or .csv file (multipart): returns sheets, headers, detected type and mapping |
| GET | `/api/imports/{batch_id}` | imports.finance or imports.hr or imports.procurement | One import; while staged it carries headers, sample rows and the suggested mapping |
| POST | `/api/imports/{batch_id}/preview` | imports.finance or imports.hr or imports.procurement | Validate every row with a mapping; nothing is written |
| POST | `/api/imports/{batch_id}/commit` | imports.finance or imports.hr or imports.procurement | Import the valid rows in one transaction; existing rows are skipped |
| POST | `/api/imports/{batch_id}/undo` | imports.finance or imports.hr or imports.procurement | Remove everything the import created (refused if later records depend on it) |

### Webhooks

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/webhooks` | integrations.view | Webhook subscriptions and the events available |
| POST | `/api/webhooks` | integrations.manage | Create an inbound endpoint or an outbound subscription; the secret is returned once |
| GET | `/api/webhooks/deliveries` | integrations.view | Delivery log (outbound attempts and inbound events) |
| POST | `/api/webhooks/deliveries/{delivery_id}/retry` | integrations.manage | Retry a failed outbound delivery |
| POST | `/api/webhooks/inbound/{subscription_id}` | none (public): authenticated by the subscription's secret token in the X-Webhook-Token header | Inbound endpoint for other systems. Body: {"event": "invoice.received", "data": {...}} |
| POST | `/api/webhooks/{subscription_id}/test` | integrations.manage | Send a test delivery now; a 2xx answer verifies an outbound subscription |
| POST | `/api/webhooks/{subscription_id}/rotate-secret` | integrations.manage | Replace the secret; the new one is returned once |
| DELETE | `/api/webhooks/{subscription_id}` | integrations.manage | Delete a subscription |

### Workflows

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/workflows` | workflows.view | Workflows with run statistics |
| POST | `/api/workflows` | workflows.manage | Create a workflow from a graph or from a template |
| GET | `/api/workflows/catalogue` | workflows.view | For the editor: node types, available steps, trigger events, record types and the templates |
| POST | `/api/workflows/validate` | workflows.view | Check a graph without saving it (422 names the first problem) |
| GET | `/api/workflows/runs` | workflows.view | Run history, newest first; details are hidden for categories the caller may not read |
| GET | `/api/workflows/runs/{run_id}` | workflows.view | One run with its step timeline, outputs and errors |
| GET | `/api/workflows/{workflow_id}` | workflows.view | One workflow with its graph and recent runs |
| PATCH | `/api/workflows/{workflow_id}` | workflows.manage | Rename, edit the graph, activate or deactivate |
| DELETE | `/api/workflows/{workflow_id}` | workflows.manage | Delete a workflow (its run history is kept) |
| POST | `/api/workflows/{workflow_id}/run` | workflows.manage or workflows.run.<category> | Run now as the caller, on a record when the workflow works on one |

### Agent

| Method | Path | Permission | Summary |
| --- | --- | --- | --- |
| GET | `/api/agent/tools` | agent.use | Every tool with risk tier, arguments, examples and whether the caller may use it |
| GET | `/api/agent/suggestions` | agent.use | Suggested prompts for a module, limited to what the caller's role can do |
| GET | `/api/agent/conversations` | agent.use | The caller's conversations, newest first |
| POST | `/api/agent/conversations` | agent.use | Start a conversation |
| GET | `/api/agent/conversations/{conversation_id}` | agent.use | A conversation with its messages; assistant messages embed their run |
| PATCH | `/api/agent/conversations/{conversation_id}` | agent.use | Rename a conversation |
| DELETE | `/api/agent/conversations/{conversation_id}` | agent.use | Delete a conversation (audit entries of its runs remain) |
| POST | `/api/agent/conversations/{conversation_id}/messages` | agent.use | Send a message. Default: server-sent events (run, stage, plan, tool, block, confirmation, message, done). `?stream=false` returns JSON. |
| POST | `/api/agent/ask` | agent.use | Send a message, creating a conversation when `conversation_id` is omitted (for the agent dock). Same streaming behaviour as the messages route. |
| GET | `/api/agent/runs/{run_id}` | agent.use | One run with stages, plan, tools, blocks and the live approval status |
| POST | `/api/agent/runs/{run_id}/confirm` | agent.use | Confirm a previewed action; executes exactly the previewed arguments |
| POST | `/api/agent/runs/{run_id}/cancel` | agent.use | Cancel a run that waits for confirmation or for an answer; nothing is executed |
| GET | `/api/agent/runs/{run_id}/blocks/{index}/export` | agent.use | Download a table block of a run as CSV or XLSX |
| POST | `/api/agent/attachments` | agent.use | Attach a file for the next message (CSV/XLSX is staged for import; TXT/MD/PDF/DOCX/JSON goes to Documents) |

## Route details

### Session

#### GET `/api/health`

Liveness, version and which engine answers the agent

- Permission: none (public)
- Response: JSON `Health`

#### GET `/api/auth/users`

Demo users that can sign in (no passwords: demo sign-in)

- Permission: none (public)
- Response: JSON `list of DemoUser`

#### POST `/api/auth/login`

Sign in as a demo user; sets the signed HttpOnly session cookie

- Permission: none (public)
- Body: JSON `LoginIn`
- Response: JSON `SessionInfo`

#### POST `/api/auth/logout`

Sign out

- Permission: none (public)
- Response: JSON `Ok`

#### GET `/api/auth/me`

The signed-in user, active company and permission keys

- Permission: signed in
- Response: JSON `SessionInfo`

#### POST `/api/auth/switch-company`

Make another company the session's active company (must be a member)

- Permission: signed in
- Body: JSON `SwitchCompanyIn`
- Response: JSON `SessionInfo`

#### GET `/api/companies`

Companies the user belongs to

- Permission: signed in
- Response: JSON `list of CompanyBrief`

#### POST `/api/companies`

Create an empty company; the caller becomes its Administrator

- Permission: signed in
- Body: JSON `CompanyIn`
- Response: JSON `Company`

#### GET `/api/company`

Profile of the active company with its departments

- Permission: signed in
- Response: JSON `Company`

#### PATCH `/api/company`

Update the company profile

- Permission: admin.manage
- Body: JSON `CompanyPatch`
- Response: JSON `Company`

#### GET `/api/meta`

Enumerations and reference lists for filters and forms

- Permission: signed in
- Response: JSON `Meta`

### Dashboard

#### GET `/api/dashboard`

Executive dashboard: KPIs, charts, alerts, activity and insights

- Permission: signed in
- Note: Each widget carries its own `allowed`; nothing is refused as a whole.
- Query `period` (string or null): this_month, last_month, this_quarter (default), last_quarter, ytd, last_12_months
- Response: JSON `Dashboard`

#### GET `/api/dashboard/insights`

Rule-computed insights the caller may see, each with its numbers and a drill-down link

- Permission: signed in
- Query `period` (string or null)
- Response: JSON `list of Insight`

#### GET `/api/attention`

What needs the caller's attention (approvals, own tasks, role-specific queues)

- Permission: signed in
- Response: JSON `Attention`

#### GET `/api/search`

Global search across records (command palette)

- Permission: signed in
- Note: Results are limited to record types and scopes the caller may read.
- Query `q` (string, default ``): At least two characters
- Query `limit` (integer, default `6`)
- Response: JSON `SearchResults`

#### GET `/api/notifications`

The caller's notifications

- Permission: signed in
- Query `unread_only` (boolean, default `False`)
- Query `limit` (integer, default `50`)
- Response: JSON `NotificationList`

#### POST `/api/notifications/read-all`

Mark all own notifications as read

- Permission: signed in
- Response: JSON `NotificationList`

#### POST `/api/notifications/{notification_id}/read`

Mark one own notification as read

- Permission: signed in
- Path `notification_id` (string, required)
- Response: JSON `NotificationList`

### Analytics

#### GET `/api/analytics/recruitment-vs-budget`

Recruitment spend against the quarterly budget and its effect on HR and company budgets

- Permission: finance.read or finance.dept.read (HR department)
- Query `fiscal_year` (integer or null)
- Query `quarter` (integer or null)
- Response: JSON object

#### GET `/api/analytics/headcount-vs-revenue`

Quarterly headcount growth against revenue growth

- Permission: finance.read
- Query `quarters` (integer, default `5`)
- Response: JSON object

#### GET `/api/analytics/supplier-risk`

Suppliers with overdue deliveries and outstanding invoices

- Permission: procurement.read
- Note: plus finance.read or finance.ap_po.read for invoices
- Response: JSON object

#### GET `/api/analytics/department-scorecards`

One row per department across HR, finance, projects and approvals

- Permission: operations.read
- Response: JSON object

### Finance

#### GET `/api/finance/overview`

Income, expenses, cash movements, open balances and the 12-month series

- Permission: finance.read
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Response: JSON `FinanceOverview`

#### GET `/api/finance/invoices`

Invoices with filters, sorting and pagination

- Permission: finance.read or finance.ap_po.read (AP invoices linked to purchase orders only)
- Query `type` (string or null): AR or AP
- Query `status` (string or null): draft, sent, partially_paid, paid, overdue, void or outstanding (= unpaid)
- Query `customer_id` (string or null)
- Query `supplier_id` (string or null)
- Query `department_id` (string or null)
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `due_from` (string or null)
- Query `due_to` (string or null)
- Query `q` (string or null)
- Query `source` (string or null)
- Query `po_linked` (boolean or null)
- Query `sort` (string or null): issue_date, due_date, number, counterparty, total, net, status, balance, type
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Invoice_`

#### POST `/api/finance/invoices`

Create an invoice (draft or sent)

- Permission: finance.manage
- Body: JSON `InvoiceIn`
- Response: JSON `Invoice`

#### GET `/api/finance/invoices/export`

Export invoices (same filters) as CSV or XLSX

- Permission: finance.read or finance.ap_po.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `type` (string or null)
- Query `status` (string or null)
- Query `customer_id` (string or null)
- Query `supplier_id` (string or null)
- Query `department_id` (string or null)
- Query `period` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `due_from` (string or null)
- Query `due_to` (string or null)
- Query `q` (string or null)
- Query `source` (string or null)
- Query `po_linked` (boolean or null)
- Response: see description

#### GET `/api/finance/invoices/{invoice_id}`

One invoice with lines, payments and pending payment requests

- Permission: finance.read or finance.ap_po.read
- Path `invoice_id` (string, required)
- Response: JSON `Invoice`

#### PATCH `/api/finance/invoices/{invoice_id}`

Edit a draft invoice

- Permission: finance.manage
- Path `invoice_id` (string, required)
- Body: JSON `InvoicePatch`
- Response: JSON `Invoice`

#### POST `/api/finance/invoices/{invoice_id}/send`

Post a draft invoice (AR: sent, AP: recorded); it enters the ledger

- Permission: finance.manage
- Path `invoice_id` (string, required)
- Response: JSON `Invoice`

#### POST `/api/finance/invoices/{invoice_id}/void`

Void an invoice that has no payments

- Permission: finance.manage
- Path `invoice_id` (string, required)
- Body: JSON `VoidIn`
- Response: JSON `Invoice`

#### POST `/api/finance/invoices/{invoice_id}/payments`

Record a payment (internal record only: no bank transfer is executed)

- Permission: finance.manage
- Note: A supplier payment becomes an approval request; it is recorded only when approved by someone else.
- Path `invoice_id` (string, required)
- Body: JSON `PaymentIn`
- Response: JSON `ActionOutcome`

#### GET `/api/finance/ageing`

Open balances by age bucket and counterparty

- Permission: finance.read or finance.ap_po.read
- Query `type` (string, default `AR`): AR or AP
- Response: JSON `Ageing`

#### GET `/api/finance/expenses`

Expenses the caller may see

- Permission: expenses.submit (own) or finance.dept.read (own department) or finance.read (all)
- Query `status` (string or null)
- Query `category` (string or null)
- Query `department_id` (string or null)
- Query `employee_id` (string or null)
- Query `mine` (boolean, default `False`)
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `q` (string or null)
- Query `sort` (string or null): date, amount, status, category, employee, number, department
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Expense_`

#### POST `/api/finance/expenses`

Record an expense and submit it

- Permission: expenses.submit
- Note: Approved automatically up to the policy limit, otherwise submitted to the approval chain.
- Body: JSON `ExpenseIn`
- Response: JSON `ActionOutcome`

#### GET `/api/finance/expenses/export`

Export expenses (same filters and scope) as CSV or XLSX

- Permission: expenses.submit or finance.dept.read or finance.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `status` (string or null)
- Query `category` (string or null)
- Query `department_id` (string or null)
- Query `employee_id` (string or null)
- Query `mine` (boolean, default `False`)
- Query `period` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `q` (string or null)
- Response: see description

#### GET `/api/finance/expenses/{expense_id}`

One expense with its approval request

- Permission: expenses.submit (own) or finance.dept.read or finance.read
- Path `expense_id` (string, required)
- Response: JSON `Expense`

#### POST `/api/finance/expenses/{expense_id}/reimburse`

Mark an approved expense as reimbursed (internal record only)

- Permission: finance.manage
- Path `expense_id` (string, required)
- Response: JSON `Expense`

#### GET `/api/finance/budgets`

Budget lines with actual spend

- Permission: finance.read or finance.dept.read (own department)
- Query `fiscal_year` (integer or null)
- Query `quarter` (integer or null)
- Query `department_id` (string or null)
- Query `category` (string or null)
- Response: JSON `BudgetList`

#### POST `/api/finance/budgets`

Create or change a budget line (goes to approval)

- Permission: finance.manage
- Note: High risk: applied only after the approval chain approves.
- Body: JSON `BudgetIn`
- Response: JSON `ActionOutcome`

#### GET `/api/finance/budgets/export`

Export budget lines as CSV or XLSX

- Permission: finance.read or finance.dept.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `fiscal_year` (integer or null)
- Query `quarter` (integer or null)
- Query `department_id` (string or null)
- Query `category` (string or null)
- Response: see description

#### GET `/api/finance/budget-vs-actual`

Budget against actual spend for one quarter, by department and line

- Permission: finance.read or finance.dept.read (own department)
- Query `fiscal_year` (integer or null)
- Query `quarter` (integer or null)
- Query `department_id` (string or null)
- Response: JSON `BudgetVsActual`

#### GET `/api/finance/ledger`

General ledger entries (double entry)

- Permission: finance.read
- Query `account` (string or null)
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `source_type` (string or null)
- Query `q` (string or null)
- Query `sort` (string or null): date, account, debit, credit
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `100`)
- Response: JSON `Page_LedgerEntry_`

#### GET `/api/finance/ledger/export`

Export ledger entries as CSV or XLSX

- Permission: finance.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `account` (string or null)
- Query `period` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `source_type` (string or null)
- Query `q` (string or null)
- Response: see description

#### GET `/api/finance/ledger/accounts`

General ledger overview: movement and balance per account

- Permission: finance.read
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Response: JSON `TrialBalance`

#### GET `/api/finance/department-spending`

Operating spend per department and category

- Permission: finance.read or finance.dept.read (own department)
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Response: JSON `DepartmentSpending`

#### GET `/api/finance/reports/financial`

Management report: P&L, variance, budget vs actual, ageing. `format=md\|xlsx` downloads it.

- Permission: finance.read
- Query `period` (string or null): this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD
- Query `format` (string, default `json`): json, md or xlsx
- Response: JSON `FinancialReport`

### HR

#### GET `/api/hr/employees`

Employee directory (never contains salary or personal data)

- Permission: directory.read
- Query `q` (string or null)
- Query `department_id` (string or null)
- Query `status` (string or null, default `active`): active, terminated or all
- Query `location` (string or null)
- Query `manager_id` (string or null)
- Query `hired_from` (string or null)
- Query `hired_to` (string or null)
- Query `sort` (string or null): name, title, department, hire_date, location, number
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Employee_`

#### POST `/api/hr/employees`

Add an employee (a hire); starts onboarding workflows

- Permission: hr.manage
- Body: JSON `EmployeeIn`
- Response: JSON `EmployeeProfile`

#### GET `/api/hr/employees/export`

Export the directory as CSV or XLSX (directory fields only)

- Permission: directory.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `q` (string or null)
- Query `department_id` (string or null)
- Query `status` (string or null, default `active`)
- Query `location` (string or null)
- Response: see description

#### GET `/api/hr/employees/{employee_id}`

Employee profile filtered to what the caller may see

- Permission: directory.read
- Note: salary needs hr.salary.read, personal data hr.personal.read, leave data hr.team.read or hr.records.read; own profile shows everything. Withheld groups are listed in `restricted`.
- Path `employee_id` (string, required)
- Response: JSON `EmployeeProfile`

#### POST `/api/hr/employees/{employee_id}/salary-change`

Propose a salary change (goes to approval)

- Permission: hr.manage
- Note: High risk: applied only after the approval chain approves.
- Path `employee_id` (string, required)
- Body: JSON `SalaryChangeIn`
- Response: JSON `ActionOutcome`

#### POST `/api/hr/employees/{employee_id}/change`

Propose a change to title, department, manager, location or employment type

- Permission: hr.manage
- Note: High risk: applied only after the approval chain approves.
- Path `employee_id` (string, required)
- Body: JSON `EmployeeChangeIn`
- Response: JSON `ActionOutcome`

#### GET `/api/hr/organisation`

Departments, heads, headcount and the reporting tree

- Permission: directory.read
- Response: JSON `Organisation`

#### GET `/api/hr/headcount`

Headcount by department and location; joiners and leavers per quarter

- Permission: directory.read
- Response: JSON `Headcount`

#### GET `/api/hr/joiners`

Employees who joined in a period

- Permission: directory.read
- Query `period` (string or null)
- Response: JSON `Joiners`

#### GET `/api/hr/leave`

Leave requests

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `status` (string or null)
- Query `employee_id` (string or null)
- Query `department_id` (string or null)
- Query `leave_type` (string or null)
- Query `mine` (boolean, default `False`)
- Query `on_date` (string or null): Only leave that covers this day
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `sort` (string or null): start_date, end_date, employee, status, days, department, created_at
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `LeavePage`

#### POST `/api/hr/leave`

Request leave

- Permission: hr.self
- Note: Own leave; hr.manage may enter leave for someone else. Goes to the approval chain.
- Body: JSON `LeaveIn`
- Response: JSON `ActionOutcome`

#### GET `/api/hr/leave/export`

Export leave requests (same scope) as CSV or XLSX

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `format` (string, default `csv`): csv or xlsx
- Query `status` (string or null)
- Query `employee_id` (string or null)
- Query `department_id` (string or null)
- Query `leave_type` (string or null)
- Query `mine` (boolean, default `False`)
- Query `on_date` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Response: see description

#### GET `/api/hr/leave/on-leave`

Who is on approved leave on a day (default today), within the caller's scope

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `date` (string or null)
- Response: JSON `OnLeave`

#### GET `/api/hr/leave/balance`

Annual leave balance (own by default)

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `employee_id` (string or null)
- Response: JSON `LeaveBalance`

#### GET `/api/hr/leave/{leave_id}`

One leave request with its approval request

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Path `leave_id` (string, required)
- Response: JSON `LeaveRequest`

#### GET `/api/hr/attendance`

Attendance records (last 90 days are kept)

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `employee_id` (string or null)
- Query `department_id` (string or null)
- Query `period` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `status` (string or null)
- Query `sort` (string or null): date, employee, status, hours
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `100`)
- Response: JSON `AttendancePage`

#### GET `/api/hr/attendance/export`

Export attendance (same scope) as CSV or XLSX

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `format` (string, default `csv`): csv or xlsx
- Query `employee_id` (string or null)
- Query `department_id` (string or null)
- Query `period` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `status` (string or null)
- Response: see description

#### GET `/api/hr/attendance/report`

Attendance summary per employee and department (default: this month)

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `period` (string or null)
- Query `department_id` (string or null)
- Response: JSON `AttendanceReport`

#### GET `/api/hr/recruitment/openings`

Job openings with candidate counts per stage

- Permission: hr.records.read or hr.team.read (own department)
- Query `status` (string or null)
- Response: JSON `list of Opening`

#### GET `/api/hr/recruitment/candidates`

Candidates

- Permission: hr.records.read
- Query `opening_id` (string or null)
- Query `stage` (string or null)
- Query `q` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `100`)
- Response: JSON `Page_Candidate_`

#### GET `/api/hr/recruitment/pipeline`

Recruitment pipeline: openings and candidates by stage

- Permission: hr.records.read or hr.team.read (own department)
- Response: JSON `Pipeline`

#### POST `/api/hr/recruitment/candidates/{candidate_id}/move`

Move a candidate to another stage

- Permission: hr.manage
- Path `candidate_id` (string, required)
- Body: JSON `StageIn`
- Response: JSON `Candidate`

#### GET `/api/hr/payroll/runs`

Payroll runs (simulated administrative records; nothing is paid)

- Permission: payroll.read
- Response: JSON `PayrollRuns`

#### POST `/api/hr/payroll/runs`

Prepare a draft payroll run for a month (a record only)

- Permission: payroll.manage
- Body: JSON `PayrollRunIn`
- Response: JSON `PayrollRun`

#### GET `/api/hr/payroll/runs/{run_id}`

One payroll run with totals by department

- Permission: payroll.read
- Note: Individual payslips only with payroll.manage.
- Path `run_id` (string, required)
- Response: JSON `PayrollRun`

#### GET `/api/hr/payroll/summary`

Payroll totals by month and department

- Permission: payroll.read
- Query `period` (string or null)
- Response: JSON `PayrollSummary`

#### GET `/api/hr/payroll/my-payslips`

The caller's own payslips

- Permission: hr.self
- Response: JSON `Payslips`

#### GET `/api/hr/onboarding`

Onboarding checklists of recent joiners

- Permission: hr.self (own) or hr.team.read (own department) or hr.records.read (all)
- Query `employee_id` (string or null)
- Response: JSON `Onboarding`

#### POST `/api/hr/onboarding/tasks/{task_id}/complete`

Mark an onboarding task done (or reopen it)

- Permission: hr.manage, the employee's department manager, or the employee
- Path `task_id` (string, required)
- Body: JSON `DoneIn`
- Response: JSON object

#### POST `/api/hr/onboarding/{employee_id}`

Create the standard onboarding checklist for an employee

- Permission: hr.manage
- Path `employee_id` (string, required)
- Response: JSON `OnboardingCreated`

### Procurement

#### GET `/api/procurement/overview`

Counts by status, overdue deliveries, spend this quarter, contracts expiring

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Response: JSON `ProcurementOverview`

#### GET `/api/procurement/catalog`

Catalogue items that can be requested

- Permission: procurement.requisition
- Response: JSON `list of CatalogItem`

#### GET `/api/procurement/suppliers`

Supplier directory with delivery performance

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Query `q` (string or null)
- Query `category` (string or null)
- Query `preferred` (boolean or null)
- Query `sort` (string or null): name, category, quality, reliability, country
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Supplier_`

#### POST `/api/procurement/suppliers`

Add a supplier

- Permission: procurement.manage
- Body: JSON `SupplierIn`
- Response: JSON `Supplier`

#### GET `/api/procurement/suppliers/export`

Export suppliers as CSV or XLSX

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Query `format` (string, default `csv`): csv or xlsx
- Query `q` (string or null)
- Query `category` (string or null)
- Response: see description

#### GET `/api/procurement/suppliers/performance`

Suppliers ranked from the weakest on-time delivery rate

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Response: JSON `SupplierPerformance`

#### GET `/api/procurement/suppliers/{supplier_id}`

Supplier profile: performance, open orders, deliveries, spend, invoice exposure

- Permission: procurement.read
- Note: Invoice exposure only with finance.read or finance.ap_po.read.
- Path `supplier_id` (string, required)
- Response: JSON `Supplier`

#### GET `/api/procurement/quotations`

Quotations

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Query `supplier_id` (string or null)
- Query `status` (string or null)
- Query `item_id` (string or null)
- Query `valid_only` (boolean, default `False`)
- Query `q` (string or null)
- Query `limit` (integer, default `200`)
- Response: JSON `list of Quotation`

#### POST `/api/procurement/quotations/compare`

Supplier comparison: price, delivery time, quality, payment terms, reliability (weighted)

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Body: JSON `CompareIn`
- Response: JSON `Comparison`

#### GET `/api/procurement/quotations/{quotation_id}`

One quotation with its lines

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Path `quotation_id` (string, required)
- Response: JSON `Quotation`

#### GET `/api/procurement/requisitions`

Purchase requisitions

- Permission: procurement.requisition (own) or procurement.dept.read (own department) or procurement.read (all)
- Query `status` (string or null)
- Query `department_id` (string or null)
- Query `mine` (boolean, default `False`)
- Query `q` (string or null)
- Query `sort` (string or null): created_at, total, status, number, requester, department
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Requisition_`

#### POST `/api/procurement/requisitions`

Create a draft requisition (nothing is ordered)

- Permission: procurement.requisition
- Body: JSON `RequisitionIn`
- Response: JSON `Requisition`

#### GET `/api/procurement/requisitions/export`

Export requisitions (same scope) as CSV or XLSX

- Permission: procurement.requisition or procurement.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `status` (string or null)
- Query `department_id` (string or null)
- Query `mine` (boolean, default `False`)
- Query `q` (string or null)
- Response: see description

#### GET `/api/procurement/requisitions/{requisition_id}`

One requisition with lines and approval request

- Permission: procurement.requisition (own) or procurement.dept.read or procurement.read
- Path `requisition_id` (string, required)
- Response: JSON `Requisition`

#### POST `/api/procurement/requisitions/{requisition_id}/submit`

Submit an own draft requisition

- Permission: procurement.requisition
- Note: Requester only. Auto-approved up to the policy limit, otherwise sent to the approval chain.
- Path `requisition_id` (string, required)
- Response: JSON `ActionOutcome`

#### POST `/api/procurement/requisitions/{requisition_id}/cancel`

Cancel a draft or approved requisition

- Permission: procurement.requisition (requester) or procurement.manage
- Path `requisition_id` (string, required)
- Response: JSON `Requisition`

#### POST `/api/procurement/requisitions/{requisition_id}/order`

Turn an approved requisition into a draft purchase order

- Permission: procurement.manage or procurement.po.prepare (Procurement department only)
- Path `requisition_id` (string, required)
- Body: JSON `OrderRequisitionIn`
- Response: JSON `ActionOutcome`

#### GET `/api/procurement/purchase-orders`

Purchase orders

- Permission: procurement.read (all) or procurement.dept.read (own department)
- Query `status` (string or null): One status, or `pending` = awaiting approval, approved, issued or partially received
- Query `supplier_id` (string or null)
- Query `department_id` (string or null)
- Query `period` (string or null)
- Query `q` (string or null)
- Query `sort` (string or null): order_date, number, supplier, net, total, status, expected_date, department
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `PurchaseOrderPage`

#### POST `/api/procurement/purchase-orders`

Create a draft purchase order (commits nothing)

- Permission: procurement.manage or procurement.po.prepare (Procurement department only)
- Body: JSON `PurchaseOrderIn`
- Response: JSON `PurchaseOrder`

#### GET `/api/procurement/purchase-orders/export`

Export purchase orders (same scope) as CSV or XLSX

- Permission: procurement.read or procurement.dept.read
- Query `format` (string, default `csv`): csv or xlsx
- Query `status` (string or null)
- Query `supplier_id` (string or null)
- Query `department_id` (string or null)
- Query `period` (string or null)
- Query `q` (string or null)
- Response: see description

#### POST `/api/procurement/purchase-orders/from-quotation`

Draft (and optionally submit) a purchase order from a quotation

- Permission: procurement.manage or procurement.po.prepare (Procurement department only)
- Body: JSON `FromQuotationIn`
- Response: JSON `ActionOutcome`

#### GET `/api/procurement/purchase-orders/{po_id}`

One purchase order with lines, deliveries and approval chain

- Permission: procurement.read or procurement.dept.read (own department)
- Path `po_id` (string, required)
- Response: JSON `PurchaseOrder`

#### PATCH `/api/procurement/purchase-orders/{po_id}`

Edit a draft purchase order

- Permission: procurement.manage or procurement.po.prepare
- Note: Drafts only. The status is not editable: sending `status` is rejected.
- Path `po_id` (string, required)
- Body: JSON `PurchaseOrderPatch`
- Response: JSON `PurchaseOrder`

#### POST `/api/procurement/purchase-orders/{po_id}/submit`

Submit a draft purchase order for approval

- Permission: procurement.manage or procurement.po.prepare
- Note: Always creates an approval request; the requester cannot approve it.
- Path `po_id` (string, required)
- Response: JSON `ActionOutcome`

#### POST `/api/procurement/purchase-orders/{po_id}/issue`

Issue an approved purchase order (recorded internally; transmission is reported honestly)

- Permission: procurement.manage
- Note: Only for a purchase order whose approval request is fully approved.
- Path `po_id` (string, required)
- Response: JSON `ActionOutcome`

#### POST `/api/procurement/purchase-orders/{po_id}/cancel`

Cancel a draft or approved purchase order

- Permission: procurement.manage or procurement.po.prepare (Procurement department only)
- Path `po_id` (string, required)
- Response: JSON `PurchaseOrder`

#### GET `/api/procurement/deliveries`

Delivery tracking

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Query `state` (string or null): overdue, delivered, delivered_late or open
- Query `supplier_id` (string or null)
- Query `po_id` (string or null)
- Query `period` (string or null)
- Query `sort` (string or null): expected_date, supplier, actual_date, number
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `enterpriseos__api__schemas__Page_Delivery___1`

#### GET `/api/procurement/deliveries/export`

Export deliveries as CSV or XLSX

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Query `format` (string, default `csv`): csv or xlsx
- Query `state` (string or null)
- Query `supplier_id` (string or null)
- Query `period` (string or null)
- Response: see description

#### POST `/api/procurement/deliveries/{delivery_id}/receive`

Record that a delivery arrived

- Permission: procurement.manage
- Path `delivery_id` (string, required)
- Body: JSON `ReceiveIn`
- Response: JSON `enterpriseos__api__schemas__Delivery`

#### GET `/api/procurement/spend`

Committed procurement spend by category, supplier, department and month

- Permission: procurement.read
- Note: Members of the Procurement department (buyers) can read as well.
- Query `period` (string or null)
- Response: JSON `SpendAnalysis`

### Projects

#### GET `/api/projects`

Company project list with computed health and progress

- Permission: projects.read
- Note: Budget and cost only with projects.read_all.
- Query `status` (string or null): active, planned, in_progress, on_hold, completed, cancelled
- Query `department_id` (string or null)
- Query `health` (string or null): on_track, at_risk, delayed, stale
- Query `q` (string or null)
- Query `mine` (boolean, default `False`)
- Response: JSON `ProjectList`

#### GET `/api/projects/allocations`

Resource allocation; people above 100% are flagged

- Permission: projects.read (own rows) or projects.read_all (everyone)
- Query `project_id` (string or null)
- Query `over_allocated_only` (boolean, default `False`)
- Response: JSON `Allocations`

#### GET `/api/projects/{project_id}`

One project with milestones, tasks and allocation

- Permission: projects.read
- Note: Without projects.read_all: own tasks only, no financials.
- Path `project_id` (string, required)
- Response: JSON `Project`

#### PATCH `/api/projects/{project_id}`

Post a project status update

- Permission: projects.manage_dept
- Note: Department-scoped: own department's projects only.
- Path `project_id` (string, required)
- Body: JSON `ProjectPatch`
- Response: JSON `Project`

#### GET `/api/tasks`

Tasks

- Permission: projects.read (own tasks) or projects.read_all (all tasks)
- Query `project_id` (string or null)
- Query `status` (string or null): open, todo, in_progress, blocked, done
- Query `assignee_id` (string or null)
- Query `mine` (boolean, default `False`)
- Query `overdue` (boolean or null)
- Query `due_within_days` (integer or null)
- Query `q` (string or null)
- Query `sort` (string or null): due_date, status, priority, assignee, project, number
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `100`)
- Response: JSON `Page_Task_`

#### POST `/api/tasks`

Create a task

- Permission: projects.read
- Note: For oneself; assigning to others needs projects.manage_dept in the project's department.
- Body: JSON `TaskIn`
- Response: JSON `Task`

#### GET `/api/tasks/export`

Export tasks (same scope) as CSV or XLSX

- Permission: projects.read or projects.read_all
- Query `format` (string, default `csv`): csv or xlsx
- Query `project_id` (string or null)
- Query `status` (string or null)
- Query `mine` (boolean, default `False`)
- Query `overdue` (boolean or null)
- Response: see description

#### PATCH `/api/tasks/{task_id}`

Update a task

- Permission: projects.read (own task: status) or projects.manage_dept (own department: all)
- Path `task_id` (string, required)
- Body: JSON `TaskPatch`
- Response: JSON `Task`

### Operations

#### GET `/api/operations/kpis`

Operational KPIs: on-time delivery, overdue tasks, approval cycle time, project health

- Permission: operations.read
- Response: JSON `Kpis`

#### GET `/api/operations/department-performance`

Per-department headcount, projects, task discipline and budget use

- Permission: operations.read
- Note: Budget columns only with finance.read or finance.dept.read.
- Response: JSON `DepartmentPerformance`

#### GET `/api/operations/bottlenecks`

Where work is stuck right now

- Permission: operations.read
- Response: JSON `Bottlenecks`

#### GET `/api/operations/delayed-projects`

Delayed and stale projects

- Permission: projects.read
- Response: JSON `DelayedProjects`

#### GET `/api/operations/weekly-report`

Weekly operational report. `format=md\|xlsx` downloads it.

- Permission: operations.read
- Query `format` (string, default `json`): json, md or xlsx
- Response: JSON `WeeklyReport`

### Sales

#### GET `/api/sales/customers`

Customers with receivables

- Permission: sales.read or sales.manage (Sales department)
- Query `q` (string or null)
- Query `sort` (string or null): name, country, revenue, industry
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Customer_`

#### POST `/api/sales/customers`

Add a customer

- Permission: sales.manage
- Note: Department-scoped: effective only for the Sales department's manager.
- Body: JSON `CustomerIn`
- Response: JSON `Customer`

#### GET `/api/sales/customers/export`

Export customers as CSV or XLSX

- Permission: sales.read or sales.manage (Sales department)
- Query `format` (string, default `csv`): csv or xlsx
- Query `q` (string or null)
- Response: see description

#### GET `/api/sales/customers/{customer_id}`

Customer profile with deals and open invoices

- Permission: sales.read or sales.manage (Sales department)
- Path `customer_id` (string, required)
- Response: JSON `Customer`

#### GET `/api/sales/deals`

Deals

- Permission: sales.read or sales.manage (Sales department)
- Query `stage` (string or null)
- Query `customer_id` (string or null)
- Query `owner_id` (string or null)
- Query `open_only` (boolean, default `False`)
- Query `q` (string or null)
- Query `sort` (string or null): expected_close, value, stage, customer, updated_at
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `100`)
- Response: JSON `Page_Deal_`

#### POST `/api/sales/deals`

Create a deal

- Permission: sales.manage
- Note: Department-scoped: effective only for the Sales department's manager.
- Body: JSON `DealIn`
- Response: JSON `Deal`

#### GET `/api/sales/deals/export`

Export deals as CSV or XLSX

- Permission: sales.read or sales.manage (Sales department)
- Query `format` (string, default `csv`): csv or xlsx
- Query `stage` (string or null)
- Query `customer_id` (string or null)
- Query `open_only` (boolean, default `False`)
- Query `q` (string or null)
- Response: see description

#### POST `/api/sales/deals/{deal_id}/move`

Move a deal to another stage

- Permission: sales.manage
- Note: Department-scoped: effective only for the Sales department's manager.
- Path `deal_id` (string, required)
- Body: JSON `StageIn`
- Response: JSON `Deal`

#### GET `/api/sales/pipeline`

Pipeline by stage, win rate and weighted value

- Permission: sales.read or sales.manage (Sales department)
- Response: JSON `SalesPipeline`

#### GET `/api/sales/forecast`

Open deals by expected close month (weighted)

- Permission: sales.read or sales.manage (Sales department)
- Query `months` (integer, default `6`)
- Response: JSON `Forecast`

### Documents

#### GET `/api/documents`

Documents the caller may read; `q` searches titles and readable text

- Permission: documents.read
- Note: Text only when the classification and department allow it.
- Query `q` (string or null)
- Query `doc_type` (string or null)
- Query `department_id` (string or null)
- Query `classification` (string or null)
- Query `linked_type` (string or null)
- Query `linked_id` (string or null)
- Query `sort` (string or null): created_at, title, doc_type, size, classification
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Document_`

#### POST `/api/documents`

Upload a document (multipart; csv, xlsx, txt, md, pdf, docx, json; 25 MB)

- Permission: documents.read
- Body: multipart form `Body_upload_document_api_documents_post`
- Response: JSON `Document`

#### GET `/api/documents/{document_id}`

Document metadata and text preview

- Permission: documents.read
- Note: Text only when the classification and department allow it.
- Path `document_id` (string, required)
- Response: JSON `Document`

#### PATCH `/api/documents/{document_id}`

Change title, type, classification, department or linked record

- Permission: documents.manage
- Note: Also the uploader and the owning department's manager.
- Path `document_id` (string, required)
- Body: JSON `DocumentPatch`
- Response: JSON `Document`

#### DELETE `/api/documents/{document_id}`

Delete a document

- Permission: documents.manage
- Note: Also the uploader and the owning department's manager.
- Path `document_id` (string, required)
- Response: JSON `Deleted`

#### GET `/api/documents/{document_id}/download`

Download the original file

- Permission: documents.read
- Note: Text only when the classification and department allow it.
- Path `document_id` (string, required)
- Response: see description

### Approvals

#### GET `/api/approvals`

Approval requests the caller may see

- Permission: approvals.request (own requests) or approvals.decide (queues of own role) or approvals.read_all (everything)
- Query `scope` (string, default `all`): to_decide (my queue), mine (I requested) or all
- Query `status` (string or null): pending, approved, rejected or withdrawn
- Query `type` (string or null): purchase_order, purchase_requisition, expense, leave, budget, salary_change, employee_change, payment, invoice, policy_change
- Query `q` (string or null)
- Query `sort` (string or null): submitted_at, amount, status, number, type, requester, department
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_Approval_`

#### GET `/api/approvals/export`

Export approval requests (same visibility) as CSV or XLSX

- Permission: approvals.request or approvals.read_all
- Query `format` (string, default `csv`): csv or xlsx
- Query `scope` (string, default `all`)
- Query `status` (string or null)
- Query `type` (string or null)
- Query `q` (string or null)
- Response: see description

#### GET `/api/approvals/counts`

Queue sizes for badges: visible by status, my queue, my pending requests

- Permission: signed in
- Response: JSON `ApprovalCounts`

#### GET `/api/approvals/policies`

Approval policy: rules by request type and amount band

- Permission: signed in
- Response: JSON `list of Policy`

#### POST `/api/approvals/policies/{policy_id}/propose-change`

Propose a change to an approval rule

- Permission: approvals.policies.manage
- Note: High risk: the change is itself an approval request and applies only once approved.
- Path `policy_id` (string, required)
- Body: JSON `PolicyChangeIn`
- Response: JSON `PolicyChangeOutcome`

#### GET `/api/approvals/{request_id}`

One approval request with its step chain

- Permission: approvals.request or approvals.decide or approvals.read_all
- Path `request_id` (string, required)
- Response: JSON `Approval`

#### POST `/api/approvals/{request_id}/decide`

Approve or reject the current step

- Permission: approvals.decide
- Note: Only a person whose role the policy names for the current step, and never the requester. Rejecting needs a comment.
- Path `request_id` (string, required)
- Body: JSON `DecisionIn`
- Response: JSON `Approval`

#### POST `/api/approvals/{request_id}/withdraw`

Withdraw an own pending request

- Permission: approvals.request
- Note: Requester only, while pending.
- Path `request_id` (string, required)
- Response: JSON `Approval`

### Audit

#### GET `/api/audit`

Audit log (append-only, hash-chained)

- Permission: audit.read_own or audit.read_dept or audit.read_finance / _hr / _procurement or audit.read_all
- Note: Rows are limited to what the caller's audit permissions cover.
- Query `user_id` (string or null)
- Query `module` (string or null)
- Query `result` (string or null): success, denied, failed, pending_approval, simulated
- Query `channel` (string or null): ui, agent, workflow, integration, system
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `q` (string or null)
- Query `record_type` (string or null)
- Query `record_id` (string or null)
- Query `sort` (string or null): timestamp, user, module, action, result
- Query `order` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_AuditEntry_`

#### GET `/api/audit/export`

Export audit entries (same scope and filters) as CSV or XLSX

- Permission: audit.read_own or audit.read_dept or audit.read_finance / _hr / _procurement or audit.read_all
- Note: Rows are limited to what the caller's audit permissions cover.
- Query `format` (string, default `csv`): csv or xlsx
- Query `user_id` (string or null)
- Query `module` (string or null)
- Query `result` (string or null)
- Query `channel` (string or null)
- Query `date_from` (string or null)
- Query `date_to` (string or null)
- Query `q` (string or null)
- Response: see description

#### GET `/api/audit/filters`

Distinct users and modules for the filter controls

- Permission: audit.read_own or audit.read_dept or audit.read_finance / _hr / _procurement or audit.read_all
- Note: Rows are limited to what the caller's audit permissions cover.
- Response: JSON `AuditFilters`

#### GET `/api/audit/verify`

Recompute the hash chain and report the first entry that does not match

- Permission: audit.verify
- Response: JSON `AuditVerify`

### Administration

#### GET `/api/admin/users`

Users of the company with their roles

- Permission: admin.manage
- Response: JSON `list of AdminUser`

#### PATCH `/api/admin/users/{user_id}`

Change a user's role

- Permission: admin.manage
- Path `user_id` (string, required)
- Body: JSON `RoleIn`
- Response: JSON `AdminUser`

#### GET `/api/admin/permissions`

Permission catalogue and the role matrix

- Permission: admin.manage
- Response: JSON `PermissionMatrix`

#### PUT `/api/admin/roles/{role}/permissions`

Replace a role's permissions

- Permission: admin.manage
- Note: Segregation of duties: the administrator role cannot be granted salary, payroll, finance or approval-decision permissions.
- Path `role` (string, required)
- Body: JSON `RolePermissionsIn`
- Response: JSON `PermissionMatrix`

#### GET `/api/admin/autonomy`

Agent autonomy per risk tier

- Permission: signed in
- Response: JSON `Autonomy`

#### PUT `/api/admin/autonomy`

Change agent autonomy (low and medium tiers, confirmation lifetime)

- Permission: admin.manage
- Note: The high tier is not configurable.
- Body: JSON `AutonomyIn`
- Response: JSON `Autonomy`

#### GET `/api/admin/system`

Version, data folder, reference date, record counts

- Permission: admin.manage
- Response: JSON `SystemInfo`

#### POST `/api/admin/reset-demo`

Rebuild the demo data around today's date

- Permission: admin.manage
- Note: Demo company only.
- Response: JSON `ResetResult`

#### GET `/api/settings/model`

Which engine answers the agent; never returns a key

- Permission: signed in
- Response: JSON `ModelStatus`

#### PUT `/api/settings/model`

Save a provider key and/or select the active model

- Permission: admin.manage
- Note: The key is stored in the data folder, never in the database.
- Body: JSON `ModelIn`
- Response: JSON `ModelStatus`

#### DELETE `/api/settings/model`

Remove a stored key (`provider`) or deselect the active model

- Permission: admin.manage
- Query `provider` (string or null)
- Response: JSON `ModelStatus`

#### POST `/api/settings/model/test`

Test a provider and model with one small prompt

- Permission: admin.manage
- Note: Makes one live call to the provider.
- Body: JSON `ModelTestIn`
- Response: JSON `ModelTest`

### Integrations

#### GET `/api/integrations`

The integration marketplace: all 21 cards with status, grouped by category

- Permission: integrations.view
- Response: JSON `IntegrationOverview`

#### GET `/api/integrations/sync-runs`

Sync history across all integrations

- Permission: integrations.view
- Query `limit` (integer, default `50`)
- Response: JSON `list of SyncRun`

#### GET `/api/integrations/{key}`

One integration with its configuration fields, settings and recent sync runs

- Permission: integrations.view
- Path `key` (string, required)
- Response: JSON `Integration`

#### POST `/api/integrations/{key}/connect`

Save configuration and test the real connection

- Permission: integrations.manage
- Note: Runs a real check; the status becomes `connected` only if it succeeds.
- Path `key` (string, required)
- Body: JSON `ConnectIn`
- Response: JSON `ConnectionOutcome`

#### POST `/api/integrations/{key}/simulate`

Start the demo simulator (status `simulated`, never `connected`)

- Permission: integrations.manage
- Path `key` (string, required)
- Response: JSON `ConnectionOutcome`

#### POST `/api/integrations/{key}/sync`

Synchronise now: a simulator loads its fixture; a real pull stages rows for mapping

- Permission: integrations.manage or imports.* (real pulls)
- Path `key` (string, required)
- Response: JSON `SyncOutcome`

#### POST `/api/integrations/{key}/disconnect`

Disconnect or stop the simulator, removing simulated records

- Permission: integrations.manage
- Path `key` (string, required)
- Body: JSON `DisconnectIn`
- Response: JSON `ConnectionOutcome`

#### PATCH `/api/integrations/{key}/settings`

Data synchronisation settings: direction, frequency, record types

- Permission: integrations.manage
- Path `key` (string, required)
- Body: JSON `SettingsIn`
- Response: JSON `Integration`

#### GET `/api/integrations/{key}/sync-runs`

Sync history of one integration

- Permission: integrations.view
- Path `key` (string, required)
- Query `limit` (integer, default `50`)
- Response: JSON `list of SyncRun`

### Imports

#### GET `/api/imports/record-types`

What can be imported, with the fields of each record type

- Permission: integrations.view
- Response: JSON `list of object`

#### GET `/api/imports`

Import history

- Permission: imports.finance or imports.hr or imports.procurement
- Note: Committing needs the import permission of the record type and the write permission of the module, because rows are written through the same services.
- Query `status` (string or null)
- Response: JSON `list of ImportBatch`

#### POST `/api/imports`

Upload a .xlsx or .csv file (multipart): returns sheets, headers, detected type and mapping

- Permission: imports.finance or imports.hr or imports.procurement
- Note: Committing needs the import permission of the record type and the write permission of the module, because rows are written through the same services.
- Body: multipart form `Body_upload_import_api_imports_post`
- Response: JSON `ImportBatch`

#### GET `/api/imports/{batch_id}`

One import; while staged it carries headers, sample rows and the suggested mapping

- Permission: imports.finance or imports.hr or imports.procurement
- Note: Committing needs the import permission of the record type and the write permission of the module, because rows are written through the same services.
- Path `batch_id` (string, required)
- Query `sheet` (string or null): Pick another sheet
- Response: JSON `ImportBatch`

#### POST `/api/imports/{batch_id}/preview`

Validate every row with a mapping; nothing is written

- Permission: imports.finance or imports.hr or imports.procurement
- Note: Committing needs the import permission of the record type and the write permission of the module, because rows are written through the same services.
- Path `batch_id` (string, required)
- Body: JSON `MappingIn`
- Response: JSON `ImportPreview`

#### POST `/api/imports/{batch_id}/commit`

Import the valid rows in one transaction; existing rows are skipped

- Permission: imports.finance or imports.hr or imports.procurement
- Note: Committing needs the import permission of the record type and the write permission of the module, because rows are written through the same services.
- Path `batch_id` (string, required)
- Body: JSON `MappingIn`
- Response: JSON `ImportResult`

#### POST `/api/imports/{batch_id}/undo`

Remove everything the import created (refused if later records depend on it)

- Permission: imports.finance or imports.hr or imports.procurement
- Note: Committing needs the import permission of the record type and the write permission of the module, because rows are written through the same services.
- Path `batch_id` (string, required)
- Response: JSON `UndoResult`

### Webhooks

#### GET `/api/webhooks`

Webhook subscriptions and the events available

- Permission: integrations.view
- Response: JSON `Subscriptions`

#### POST `/api/webhooks`

Create an inbound endpoint or an outbound subscription; the secret is returned once

- Permission: integrations.manage
- Body: JSON `SubscriptionIn`
- Response: JSON `Subscription`

#### GET `/api/webhooks/deliveries`

Delivery log (outbound attempts and inbound events)

- Permission: integrations.view
- Query `subscription_id` (string or null)
- Query `direction` (string or null)
- Query `status` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `enterpriseos__api__schemas__Page_Delivery___2`

#### POST `/api/webhooks/deliveries/{delivery_id}/retry`

Retry a failed outbound delivery

- Permission: integrations.manage
- Path `delivery_id` (string, required)
- Response: JSON `enterpriseos__api__integrations__Delivery`

#### POST `/api/webhooks/inbound/{subscription_id}`

Inbound endpoint for other systems. Body: {"event": "invoice.received", "data": {...}}

- Permission: none (public): authenticated by the subscription's secret token in the X-Webhook-Token header
- Path `subscription_id` (string, required)
- Header `x-webhook-token` (string or null)
- Response: JSON `InboundResult`

#### POST `/api/webhooks/{subscription_id}/test`

Send a test delivery now; a 2xx answer verifies an outbound subscription

- Permission: integrations.manage
- Path `subscription_id` (string, required)
- Response: JSON `TestResult`

#### POST `/api/webhooks/{subscription_id}/rotate-secret`

Replace the secret; the new one is returned once

- Permission: integrations.manage
- Path `subscription_id` (string, required)
- Response: JSON `Subscription`

#### DELETE `/api/webhooks/{subscription_id}`

Delete a subscription

- Permission: integrations.manage
- Path `subscription_id` (string, required)
- Response: JSON `Deleted`

### Workflows

#### GET `/api/workflows`

Workflows with run statistics

- Permission: workflows.view
- Response: JSON `list of Workflow`

#### POST `/api/workflows`

Create a workflow from a graph or from a template

- Permission: workflows.manage
- Body: JSON `WorkflowIn`
- Response: JSON `Workflow`

#### GET `/api/workflows/catalogue`

For the editor: node types, available steps, trigger events, record types and the templates

- Permission: workflows.view
- Response: JSON object

#### POST `/api/workflows/validate`

Check a graph without saving it (422 names the first problem)

- Permission: workflows.view
- Body: JSON `Graph`
- Response: JSON `GraphCheck`

#### GET `/api/workflows/runs`

Run history, newest first; details are hidden for categories the caller may not read

- Permission: workflows.view
- Query `workflow_id` (string or null)
- Query `status` (string or null)
- Query `page` (integer, default `1`)
- Query `page_size` (integer, default `50`)
- Response: JSON `Page_WorkflowRun_`

#### GET `/api/workflows/runs/{run_id}`

One run with its step timeline, outputs and errors

- Permission: workflows.view
- Path `run_id` (string, required)
- Response: JSON `WorkflowRun`

#### GET `/api/workflows/{workflow_id}`

One workflow with its graph and recent runs

- Permission: workflows.view
- Path `workflow_id` (string, required)
- Response: JSON `Workflow`

#### PATCH `/api/workflows/{workflow_id}`

Rename, edit the graph, activate or deactivate

- Permission: workflows.manage
- Path `workflow_id` (string, required)
- Body: JSON `WorkflowPatch`
- Response: JSON `Workflow`

#### DELETE `/api/workflows/{workflow_id}`

Delete a workflow (its run history is kept)

- Permission: workflows.manage
- Path `workflow_id` (string, required)
- Response: JSON `Deleted`

#### POST `/api/workflows/{workflow_id}/run`

Run now as the caller, on a record when the workflow works on one

- Permission: workflows.manage or workflows.run.<category>
- Note: Steps run with the caller's own permissions; an approval step only waits, it never decides.
- Path `workflow_id` (string, required)
- Body: JSON `RunIn`
- Response: JSON `WorkflowRun`

### Agent

#### GET `/api/agent/tools`

Every tool with risk tier, arguments, examples and whether the caller may use it

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Response: JSON `ToolCatalogue`

#### GET `/api/agent/suggestions`

Suggested prompts for a module, limited to what the caller's role can do

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Query `module` (string or null): dashboard, agent, finance, hr, procurement, operations, projects, sales, documents, integrations, workflows, approvals, audit, administration
- Response: JSON `Suggestions`

#### GET `/api/agent/conversations`

The caller's conversations, newest first

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Response: JSON `list of Conversation`

#### POST `/api/agent/conversations`

Start a conversation

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Body: JSON `ConversationIn`
- Response: JSON `Conversation`

#### GET `/api/agent/conversations/{conversation_id}`

A conversation with its messages; assistant messages embed their run

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `conversation_id` (string, required)
- Response: JSON `Conversation`

#### PATCH `/api/agent/conversations/{conversation_id}`

Rename a conversation

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `conversation_id` (string, required)
- Body: JSON `TitleIn`
- Response: JSON `Conversation`

#### DELETE `/api/agent/conversations/{conversation_id}`

Delete a conversation (audit entries of its runs remain)

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `conversation_id` (string, required)
- Response: JSON `Deleted`

#### POST `/api/agent/conversations/{conversation_id}/messages`

Send a message. Default: server-sent events (run, stage, plan, tool, block, confirmation, message, done). `?stream=false` returns JSON.

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `conversation_id` (string, required)
- Query `stream` (boolean, default `True`): false = one JSON response instead of an event stream
- Body: JSON `MessageIn`
- Response: JSON `Reply`

#### POST `/api/agent/ask`

Send a message, creating a conversation when `conversation_id` is omitted (for the agent dock). Same streaming behaviour as the messages route.

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Query `stream` (boolean, default `True`)
- Body: JSON `AskIn`
- Response: JSON `Reply`

#### GET `/api/agent/runs/{run_id}`

One run with stages, plan, tools, blocks and the live approval status

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `run_id` (string, required)
- Response: JSON `Run`

#### POST `/api/agent/runs/{run_id}/confirm`

Confirm a previewed action; executes exactly the previewed arguments

- Permission: agent.use
- Note: Only the user who received the preview; the token is bound to the run, the user and the previewed arguments.
- Path `run_id` (string, required)
- Body: JSON `ConfirmIn`
- Response: JSON `RunResult`

#### POST `/api/agent/runs/{run_id}/cancel`

Cancel a run that waits for confirmation or for an answer; nothing is executed

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `run_id` (string, required)
- Response: JSON `RunResult`

#### GET `/api/agent/runs/{run_id}/blocks/{index}/export`

Download a table block of a run as CSV or XLSX

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Path `run_id` (string, required)
- Path `index` (integer, required)
- Query `format` (string, default `csv`): csv or xlsx
- Response: see description

#### POST `/api/agent/attachments`

Attach a file for the next message (CSV/XLSX is staged for import; TXT/MD/PDF/DOCX/JSON goes to Documents)

- Permission: agent.use
- Note: The agent acts with the caller's own permissions; each tool has its own.
- Body: multipart form `Body_upload_attachment_api_agent_attachments_post`
- Response: JSON `Attachment`

## Schemas

### ActionOutcome

Result of a write that may need approval.  ``outcome``: ``executed`` (done and recorded) · ``auto_approved`` (policy approved it automatically) · ``submitted_for_approval`` (nothing has changed yet; ``approval`` says who decides) · ``drafted``.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `outcome` | string | yes |  |
| `message` | string | yes |  |
| `record_type` | string | yes |  |
| `record` | object or null | no |  |
| `approval` | Approval or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AdminUser

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `email` | string | yes |  |
| `title` | string or null | no |  |
| `role` | string | yes |  |
| `role_name` | string | yes |  |
| `employee_id` | string or null | no |  |
| `department` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Ageing

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `type` | string | yes |  |
| `as_of` | string | yes |  |
| `buckets` | list of AgeingBucket | yes |  |
| `by_counterparty` | list of object | yes |  |
| `total_outstanding` | number | yes |  |
| `total_overdue` | number | yes |  |
| `overdue_count` | integer | yes |  |
| `invoice_count` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AgeingBucket

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `key` | string | yes |  |
| `label` | string | yes |  |
| `count` | integer | yes |  |
| `amount` | number | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Allocations

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of object | yes |  |
| `people` | list of object | yes |  |
| `over_allocated` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Answer

A selected option for the agent's clarifying question.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `field` | string or null | no |  |
| `value` | any | no |  |
| `label` | string or null | no |  |

### Approval

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `request_type` | string | yes |  |
| `type_label` | string | yes |  |
| `subject_type` | string | yes |  |
| `subject_id` | string or null | no |  |
| `title` | string | yes |  |
| `requester_id` | string | yes |  |
| `requester_name` | string | yes |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `amount` | number or null | no |  |
| `status` | string | yes | pending \| approved \| rejected \| withdrawn |
| `policy_rule` | string or null | no |  |
| `auto_approved` | boolean | no |  |
| `payload` | object or null | no |  |
| `channel` | string | no |  |
| `submitted_at` | string | yes |  |
| `decided_at` | string or null | no |  |
| `steps` | list of ApprovalStep | no |  |
| `current_step` | integer or null | no |  |
| `waiting_for` | list of string | no |  |
| `waiting_for_role` | string or null | no |  |
| `can_decide` | boolean | no |  |
| `can_withdraw` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ApprovalCounts

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `pending` | integer | no |  |
| `approved` | integer | no |  |
| `rejected` | integer | no |  |
| `withdrawn` | integer | no |  |
| `to_decide` | integer | no |  |
| `mine_pending` | integer | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ApprovalStep

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `position` | integer | yes |  |
| `approver_role` | string | yes |  |
| `role_name` | string | yes |  |
| `status` | string | yes | waiting \| pending \| approved \| rejected \| skipped |
| `escalated_from` | string or null | no | Policy role this step was escalated from, if any. |
| `approvers` | list of string | no | Names of the people who can decide this step. |
| `decided_by` | string or null | no |  |
| `decided_by_name` | string or null | no |  |
| `decided_at` | string or null | no |  |
| `comment` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AskIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `text` | string | no |  |
| `page` | PageContext or null | no |  |
| `attachment_ids` | list of string | no |  |
| `answer` | Answer or null | no |  |
| `conversation_id` | string or null | no | Omit to start a new conversation. |

### Attachment

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `filename` | string | yes |  |
| `kind` | string | yes | table (CSV/XLSX staged for import) or document (stored in Documents) |
| `size` | integer | yes |  |
| `batch_id` | string or null | no |  |
| `document_id` | string or null | no |  |
| `detected` | object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AttendancePage

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of AttendanceRow | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| `scope` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AttendanceReport

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `scope` | string | yes |  |
| `employees` | list of object | yes |  |
| `departments` | list of object | yes |  |
| `totals` | object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AttendanceRow

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | integer | yes |  |
| `employee_id` | string | yes |  |
| `employee` | string or null | no |  |
| `department` | string or null | no |  |
| `date` | string | yes |  |
| `status` | string | yes |  |
| `check_in` | string or null | no |  |
| `check_out` | string or null | no |  |
| `hours` | number | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Attention

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `as_of` | string | yes |  |
| `items` | list of object | yes |  |
| `total` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AuditEntry

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | integer | yes |  |
| `seq` | integer | yes |  |
| `timestamp` | string | yes |  |
| `user_id` | string or null | no |  |
| `user_name` | string or null | no |  |
| `role` | string or null | no |  |
| `channel` | string | yes | ui \| agent \| workflow \| integration \| system |
| `module` | string | yes |  |
| `action` | string | yes |  |
| `request_text` | string or null | no | What the user asked the agent, verbatim. |
| `plan` | list of string or null | no | The agent's action plan. |
| `tool` | string or null | no |  |
| `record_type` | string or null | no |  |
| `record_id` | string or null | no |  |
| `record_label` | string or null | no |  |
| `data_accessed` | any or null | no |  |
| `result` | string | yes | success \| denied \| failed \| pending_approval \| simulated |
| `approval_status` | string or null | no |  |
| `detail` | string or null | no |  |
| `hash` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AuditFilters

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `users` | list of object | yes |  |
| `modules` | list of string | yes |  |
| `results` | list of string | yes |  |
| `channels` | list of string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AuditVerify

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ok` | boolean | yes |  |
| `entries_checked` | integer | yes |  |
| `last_hash` | string or null | no |  |
| `problem` | object or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Autonomy

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `tiers` | list of object | yes |  |
| `confirmation_minutes` | integer | yes |  |
| `can_edit` | boolean | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### AutonomyIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `low` | string or null | no | auto \| confirm |
| `medium` | string or null | no | confirm \| auto |
| `high` | string or null | no | Not configurable; any value other than the default is refused. |
| `confirmation_minutes` | integer or null | no |  |

### Body_upload_attachment_api_agent_attachments_post

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `file` | string | yes |  |

### Body_upload_document_api_documents_post

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `file` | string | yes |  |
| `title` | string or null | no |  |
| `doc_type` | string or null | no |  |
| `department_id` | string or null | no |  |
| `classification` | string or null | no |  |
| `linked_type` | string or null | no |  |
| `linked_id` | string or null | no |  |

### Body_upload_import_api_imports_post

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `file` | string | yes |  |

### Bottlenecks

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `as_of` | string | yes |  |
| `findings` | list of object | yes |  |
| `by_severity` | map of integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### BudgetDepartment

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `department_id` | string | yes |  |
| `department` | string | yes |  |
| `budget` | number | yes |  |
| `actual` | number | yes |  |
| `variance` | number | yes |  |
| `used_pct` | number or null | no |  |
| `over_budget` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### BudgetIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `department_id` | string | yes |  |
| `category` | string | yes |  |
| `fiscal_year` | integer or null | no |  |
| `quarter` | integer or null | no |  |
| `amount` | number | yes |  |
| `notes` | string or null | no |  |

### BudgetLine

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string or null | no |  |
| `budget_id` | string or null | no |  |
| `department_id` | string | yes |  |
| `department` | string or null | no |  |
| `category` | string | yes |  |
| `category_label` | string or null | no |  |
| `fiscal_year` | integer or null | no |  |
| `quarter` | integer or null | no |  |
| `budget` | number | yes |  |
| `actual` | number | no |  |
| `variance` | number | no |  |
| `used_pct` | number or null | no |  |
| `over_budget` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### BudgetList

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `fiscal_year` | integer | yes |  |
| `items` | list of BudgetLine | yes |  |
| `categories` | list of string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### BudgetVsActual

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `fiscal_year` | integer | yes |  |
| `quarter` | integer | yes |  |
| `label` | string | yes |  |
| `start` | string | yes |  |
| `end` | string | yes |  |
| `actual_through` | string | yes |  |
| `to_date` | boolean | yes |  |
| `elapsed_pct` | number | yes |  |
| `departments` | list of BudgetDepartment | yes |  |
| `lines` | list of BudgetLine | yes |  |
| `totals` | object | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Candidate

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `opening_id` | string | yes |  |
| `opening` | string or null | no |  |
| `name` | string | yes |  |
| `email` | string or null | no |  |
| `stage` | string | yes |  |
| `channel` | string or null | no |  |
| `agency` | string or null | no |  |
| `applied_date` | string | yes |  |
| `rating` | integer or null | no |  |
| `simulated` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### CatalogItem

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `sku` | string | yes |  |
| `name` | string | yes |  |
| `category` | string | yes |  |
| `unit` | string | yes |  |
| `typical_price` | number | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Company

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `legal_name` | string or null | no |  |
| `industry` | string or null | no |  |
| `country` | string or null | no |  |
| `city` | string or null | no |  |
| `currency` | string | no |  |
| `vat_rate` | number | no |  |
| `description` | string or null | no |  |
| `is_demo` | boolean | no |  |
| `departments` | list of DepartmentInfo | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### CompanyBrief

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `is_demo` | boolean | no |  |
| `role` | string or null | no |  |
| `role_name` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### CompanyIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | yes |  |

### CompanyPatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string or null | no |  |
| `legal_name` | string or null | no |  |
| `industry` | string or null | no |  |
| `country` | string or null | no |  |
| `city` | string or null | no |  |
| `description` | string or null | no |  |

### CompareIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `quotation_ids` | list of string or null | no |  |
| `item_id` | string or null | no |  |
| `latest` | integer | no |  |
| `weights` | map of number or null | no | price, delivery_days, quality_rating, payment_terms_days, reliability |

### Comparison

Weighted supplier comparison. Scores are 0-100 per criterion; ``recommendation.reasons`` explains.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string | yes |  |
| `criteria` | list of object | yes |  |
| `items` | list of object | yes |  |
| `weights` | map of number | yes |  |
| `recommendation` | object | yes |  |
| `quotations` | list of object | yes |  |
| `price_basis` | string | yes |  |
| `note` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ConfirmIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `token` | string | yes | The confirmation token from the action preview. |

### Confirmation

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `tool` | string | yes |  |
| `summary` | string | yes |  |
| `token` | string | yes |  |
| `expires_at` | string | yes |  |
| `expired` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ConnectIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `config` | object | no | Values for the connector's config_fields. |

### ConnectionOutcome

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ok` | boolean | yes |  |
| `status` | string | yes |  |
| `message` | string | yes |  |
| `missing` | list of string | no |  |
| `removed` | map of integer or null | no |  |
| `integration` | Integration | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Conversation

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `title` | string | yes |  |
| `module` | string or null | no |  |
| `created_at` | string | yes |  |
| `updated_at` | string | yes |  |
| `message_count` | integer | no |  |
| `last_status` | string or null | no |  |
| `messages` | list of Message or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ConversationIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string or null | no |  |
| `module` | string or null | no |  |

### Customer

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `country` | string or null | no |  |
| `city` | string or null | no |  |
| `industry` | string or null | no |  |
| `segment` | string or null | no |  |
| `account_manager` | string or null | no |  |
| `status` | string | no |  |
| `revenue_total` | number | no |  |
| `open_deals` | integer | no |  |
| `open_invoices` | integer | no |  |
| `outstanding` | number | no |  |
| `overdue` | number | no |  |
| `oldest_days_overdue` | integer | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `deals` | list of object or null | no |  |
| `revenue_12_months` | number or null | no |  |
| `open_invoice_list` | list of object or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### CustomerIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `country` | string or null | no |  |
| `city` | string or null | no |  |
| `industry` | string or null | no |  |
| `segment` | string or null | no |  |
| `account_manager_id` | string or null | no |  |
| `payment_terms_days` | integer or null | no |  |
| `notes` | string or null | no |  |

### Dashboard

Every widget carries ``allowed``; restricted widgets have ``data: null`` and a ``reason``.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `as_of` | string | yes |  |
| `label` | string | yes |  |
| `personal_view` | boolean | yes |  |
| `kpis` | list of DashboardKpi | yes |  |
| `revenue_vs_expenses` | Widget | yes |  |
| `department_performance` | Widget | yes |  |
| `procurement_spending` | Widget | yes |  |
| `workforce_distribution` | Widget | yes |  |
| `outstanding_invoices` | Widget | yes |  |
| `alerts` | Widget | yes |  |
| `recent_activity` | Widget | yes |  |
| `insights` | Widget | yes |  |
| `my_work` | Widget | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DashboardKpi

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `key` | string | yes |  |
| `label` | string | yes |  |
| `allowed` | boolean | yes |  |
| `format` | string | yes |  |
| `value` | number or integer or null | no |  |
| `previous` | number or integer or null | no |  |
| `change_pct` | number or null | no |  |
| `detail` | string or null | no |  |
| `link` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Deal

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `customer_id` | string | yes |  |
| `customer` | string or null | no |  |
| `title` | string | yes |  |
| `stage` | string | yes | lead \| qualified \| proposal \| negotiation \| won \| lost |
| `value` | number | yes |  |
| `probability` | number | yes |  |
| `weighted_value` | number | no |  |
| `owner_id` | string or null | no |  |
| `owner` | string or null | no |  |
| `expected_close` | string or null | no |  |
| `created_date` | string or null | no |  |
| `closed_date` | string or null | no |  |
| `notes` | string or null | no |  |
| `simulated` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DealIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `customer_id` | string | yes |  |
| `title` | string | yes |  |
| `value` | number | yes |  |
| `stage` | string | no |  |
| `expected_close` | string or null | no |  |
| `owner_id` | string or null | no |  |
| `notes` | string or null | no |  |

### DecisionIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `decision` | string | yes | approve \| reject |
| `comment` | string or null | no |  |

### DelayedProjects

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `delayed` | list of Project | yes |  |
| `stale` | list of Project | yes |  |
| `active` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Deleted

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `deleted` | boolean | yes |  |
| `id` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DemoUser

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `email` | string | yes |  |
| `title` | string or null | no |  |
| `role` | string | yes |  |
| `role_name` | string | yes |  |
| `department` | string or null | no |  |
| `company_id` | string | yes |  |
| `company` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DepartmentInfo

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `code` | string or null | no |  |
| `head_employee_id` | string or null | no |  |
| `head` | string or null | no |  |
| `headcount` | integer | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DepartmentPerformance

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `as_of` | string | yes |  |
| `departments` | list of object | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DepartmentSpending

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `departments` | list of object | yes |  |
| `total_spend` | number | yes |  |
| `payroll_included` | boolean | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DisconnectIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `remove_simulated_records` | boolean | no |  |

### Document

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `title` | string | yes |  |
| `filename` | string | yes |  |
| `ext` | string | yes |  |
| `size` | integer | yes |  |
| `doc_type` | string | yes |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `classification` | string | yes | public \| internal \| confidential \| restricted |
| `owner_id` | string or null | no |  |
| `owner` | string or null | no |  |
| `linked_type` | string or null | no |  |
| `linked_id` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `readable` | boolean | no | False when only metadata is visible to the caller. |
| `extracted` | object or null | no | Rule-extracted invoice fields, if any. |
| `text` | string or null | no |  |
| `snippet` | string or null | no |  |
| `created_at` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### DocumentPatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string or null | no |  |
| `doc_type` | string or null | no |  |
| `classification` | string or null | no |  |
| `department_id` | string or null | no |  |
| `linked_type` | string or null | no |  |
| `linked_id` | string or null | no |  |

### DoneIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `done` | boolean | no |  |

### Employee

Directory record: never contains salary or personal data.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string or null | no |  |
| `name` | string | yes |  |
| `first_name` | string or null | no |  |
| `last_name` | string or null | no |  |
| `email` | string | yes |  |
| `title` | string | yes |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `manager_id` | string or null | no |  |
| `manager` | string or null | no |  |
| `location` | string or null | no |  |
| `employment_type` | string or null | no |  |
| `status` | string | no |  |
| `hire_date` | string or null | no |  |
| `simulated` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### EmployeeChangeIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string or null | no |  |
| `department_id` | string or null | no |  |
| `manager_id` | string or null | no |  |
| `location` | string or null | no |  |
| `employment_type` | string or null | no |  |

### EmployeeIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `email` | string | yes |  |
| `title` | string | no |  |
| `department_id` | string | yes |  |
| `manager_id` | string or null | no |  |
| `location` | string or null | no |  |
| `employment_type` | string | no |  |
| `hire_date` | string or null | no |  |
| `salary` | number | no |  |

### EmployeeProfile

A profile filtered for the caller: ``restricted`` lists the field groups that were withheld (``salary``, ``personal``, ``hr_record``).

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string or null | no |  |
| `name` | string | yes |  |
| `first_name` | string or null | no |  |
| `last_name` | string or null | no |  |
| `email` | string | yes |  |
| `title` | string | yes |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `manager_id` | string or null | no |  |
| `manager` | string or null | no |  |
| `location` | string or null | no |  |
| `employment_type` | string or null | no |  |
| `status` | string | no |  |
| `hire_date` | string or null | no |  |
| `simulated` | boolean | no |  |
| `termination_date` | string or null | no |  |
| `direct_reports` | list of object | no |  |
| `salary` | number or null | no |  |
| `personal` | object or null | no |  |
| `leave_balance` | object or null | no |  |
| `upcoming_leave` | list of object or null | no |  |
| `restricted` | list of string | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Expense

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `employee_id` | string | yes |  |
| `employee` | string or null | no |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `category` | string | yes |  |
| `description` | string | yes |  |
| `merchant` | string or null | no |  |
| `date` | string | yes |  |
| `amount` | number | yes |  |
| `status` | string | yes | draft \| submitted \| approved \| rejected \| reimbursed |
| `approval_request_id` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `approval` | Approval or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ExpenseIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `amount` | number | yes |  |
| `category` | string | no |  |
| `description` | string | yes |  |
| `merchant` | string or null | no |  |
| `date` | string or null | no |  |
| `employee_id` | string or null | no | Finance only: record on behalf of another employee. |
| `project_id` | string or null | no |  |

### FinanceOverview

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `revenue` | number | yes |  |
| `expenses` | number | yes |  |
| `net_profit` | number | yes |  |
| `margin_pct` | number or null | no |  |
| `previous` | map of number | yes |  |
| `cash_received` | number | yes |  |
| `cash_paid` | number | yes |  |
| `receivables_outstanding` | number | yes |  |
| `receivables_overdue` | number | yes |  |
| `payables_outstanding` | number | yes |  |
| `payables_overdue` | number | yes |  |
| `monthly` | list of MonthPoint | yes |  |
| `expenses_by_account` | list of object | yes |  |
| `revenue_by_account` | list of object | yes |  |
| `payment_note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### FinancialReport

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string | yes |  |
| `period` | PeriodInfo | yes |  |
| `generated_at` | string | yes |  |
| `summary` | list of object | yes |  |
| `margin_pct` | number or null | no |  |
| `accounts` | list of object | yes |  |
| `budget` | object | yes |  |
| `receivables` | Ageing | yes |  |
| `payables` | Ageing | yes |  |
| `payment_note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Forecast

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `months` | list of object | yes |  |
| `weighted_total` | number | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### FromQuotationIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `quotation_id` | string | yes |  |
| `quantity` | number or null | no |  |
| `department_id` | string or null | no |  |
| `submit` | boolean | no |  |

### Graph

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `nodes` | list of object | yes | {id, type: trigger\|action\|condition\|approval\|end, label, action?, config?, event?, subject?, position: {x, y}} |
| `edges` | list of object | yes | {id, source, target, condition?: 'true'\|'false'} |

### GraphCheck

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `valid` | boolean | yes |  |
| `graph` | Graph | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### HTTPValidationError

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `detail` | list of ValidationError | no |  |

### Headcount

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `total` | integer | yes |  |
| `by_department` | list of object | yes |  |
| `by_location` | list of object | yes |  |
| `quarters` | list of object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Health

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `status` | string | yes |  |
| `version` | string | yes |  |
| `engine` | string | yes |  |
| `engine_label` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ImportBatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `connector` | string | yes |  |
| `filename` | string | yes |  |
| `sheets` | list of object | no |  |
| `sheet` | string or null | no |  |
| `record_type` | string or null | no |  |
| `status` | string | yes | staged \| imported \| undone |
| `mapping` | map of string | no |  |
| `suggested_mapping` | map of string or null | no |  |
| `headers` | list of string or null | no |  |
| `sample` | list of object or null | no |  |
| `total_rows` | integer | no |  |
| `created_count` | integer | no |  |
| `skipped_count` | integer | no |  |
| `error_count` | integer | no |  |
| `errors` | list of object | no |  |
| `created_by_name` | string or null | no |  |
| `created_at` | string | yes |  |
| `committed_at` | string or null | no |  |
| `undone_at` | string or null | no |  |
| `can_undo` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ImportPreview

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `batch_id` | string | yes |  |
| `filename` | string | yes |  |
| `sheet` | string | yes |  |
| `record_type` | string | yes |  |
| `record_type_label` | string | yes |  |
| `mapping` | map of string | yes |  |
| `headers` | list of string | yes |  |
| `fields` | list of object | yes |  |
| `total_rows` | integer | yes |  |
| `valid_rows` | integer | yes |  |
| `error_rows` | integer | yes |  |
| `duplicate_rows` | integer | yes |  |
| `missing_columns` | list of string | yes |  |
| `errors` | list of object | yes | Row-level problems: {row, field, message} |
| `sample` | list of object | yes |  |
| `allowed` | boolean | yes |  |
| `permission` | string | yes |  |
| `note` | string or null | no |  |
| `can_import` | boolean | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ImportResult

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `batch` | ImportBatch | yes |  |
| `created` | integer | yes |  |
| `skipped` | integer | yes |  |
| `errors` | list of object | yes |  |
| `message` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### InboundResult

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `status` | string | yes |  |
| `delivery_id` | string | yes |  |
| `event` | string | yes |  |
| `result` | object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Insight

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `key` | string | yes |  |
| `text` | string | yes |  |
| `link` | string | yes |  |
| `tone` | string | yes |  |
| `numbers` | object | yes |  |
| `source` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Integration

One integration card.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `key` | string | yes |  |
| `name` | string | yes |  |
| `category` | string | yes |  |
| `description` | string | yes |  |
| `auth` | string | yes |  |
| `initials` | string | yes | Lettermark for the card tile (no third-party logos). |
| `color` | string | yes |  |
| `mode` | string | yes | real: a working path exists in this version; simulated: demo simulator only |
| `status` | string | yes | not_connected \| needs_configuration \| connected \| simulated \| error. `connected` only after a real check against the real system succeeded. |
| `simulated` | boolean | yes |  |
| `working_mode` | string | yes | What actually works today, in one sentence. |
| `requires` | list of string | no |  |
| `permissions` | list of string | yes | Scopes the integration would use. |
| `directions` | list of string | yes |  |
| `record_types` | list of string | yes |  |
| `file_import` | boolean | no |  |
| `simulator_available` | boolean | no |  |
| `fixture_records` | integer | no |  |
| `simulated_record_count` | integer | no |  |
| `simulated_records` | map of integer | no |  |
| `config_fields` | list of object | no |  |
| `config` | object | no | Non-secret values; secret fields are always empty. |
| `settings` | object | no |  |
| `frequencies` | list of string | no |  |
| `last_sync_at` | string or null | no |  |
| `last_error` | string or null | no |  |
| `connected_at` | string or null | no |  |
| `sync_note` | string | yes |  |
| `can_manage` | boolean | no |  |
| `sync_runs` | list of object or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### IntegrationOverview

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `integrations` | list of Integration | yes |  |
| `categories` | list of string | yes |  |
| `counts` | map of integer | yes |  |
| `sync_note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Invoice

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `type` | string | yes | AR (receivable) or AP (payable) |
| `number` | string | yes |  |
| `counterparty` | string | yes |  |
| `customer_id` | string or null | no |  |
| `supplier_id` | string or null | no |  |
| `issue_date` | string | yes |  |
| `due_date` | string | yes |  |
| `net` | number | yes |  |
| `vat` | number | yes |  |
| `total` | number | yes |  |
| `paid_amount` | number | no |  |
| `balance` | number | no |  |
| `status` | string | yes | draft \| sent \| partially_paid \| paid \| overdue \| void (overdue is computed) |
| `base_status` | string or null | no |  |
| `days_overdue` | integer | no |  |
| `po_id` | string or null | no |  |
| `po_number` | string or null | no |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `category` | string or null | no |  |
| `description` | string or null | no |  |
| `payment_terms` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `lines` | list of InvoiceLine or null | no |  |
| `payments` | list of Payment or null | no |  |
| `pending_payment_requests` | list of object or null | no |  |
| `payment_note` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### InvoiceIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `type` | string | yes | AR or AP |
| `counterparty` | string or null | no | Customer (AR) or supplier (AP) name. |
| `customer_id` | string or null | no |  |
| `supplier_id` | string or null | no |  |
| `number` | string or null | no | Supplier's invoice number for AP; generated for AR. |
| `issue_date` | string or null | no |  |
| `due_date` | string or null | no |  |
| `payment_terms_days` | integer or null | no |  |
| `lines` | list of InvoiceLineIn | no |  |
| `net` | number or null | no | Used when no lines are given. |
| `vat_rate` | number or null | no |  |
| `category` | string or null | no |  |
| `department_id` | string or null | no |  |
| `po_id` | string or null | no |  |
| `description` | string or null | no |  |
| `status` | string | no | draft or sent |

### InvoiceLine

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string or null | no |  |
| `description` | string | yes |  |
| `quantity` | number | no |  |
| `unit_price` | number | yes |  |
| `amount` | number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### InvoiceLineIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `description` | string | no |  |
| `quantity` | number | no |  |
| `unit_price` | number | yes |  |

### InvoicePatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `description` | string or null | no |  |
| `category` | string or null | no |  |
| `department_id` | string or null | no |  |
| `number` | string or null | no |  |
| `issue_date` | string or null | no |  |
| `due_date` | string or null | no |  |
| `lines` | list of InvoiceLineIn or null | no |  |

### Joiners

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `count` | integer | yes |  |
| `previous_count` | integer | yes |  |
| `items` | list of Employee | yes |  |
| `by_department` | list of object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Kpis

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `as_of` | string | yes |  |
| `window_days` | integer | yes |  |
| `on_time_delivery_rate` | number or null | no |  |
| `overdue_tasks` | integer | yes |  |
| `approval_cycle_days` | number or null | no |  |
| `projects_active` | integer | yes |  |
| `projects_delayed` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### LeaveBalance

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `employee_id` | string | yes |  |
| `employee` | string | yes |  |
| `year` | integer | yes |  |
| `entitled` | number | yes |  |
| `carried_over` | number | yes |  |
| `used` | number | yes |  |
| `pending` | number | yes |  |
| `remaining` | number | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### LeaveIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `start_date` | string | yes |  |
| `end_date` | string or null | no |  |
| `leave_type` | string | no |  |
| `reason` | string or null | no |  |
| `employee_id` | string or null | no | HR only: enter leave for another employee. |

### LeavePage

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of LeaveRequest | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| `scope` | string or null | no | Whose records the caller could see. |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### LeaveRequest

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `employee_id` | string | yes |  |
| `employee` | string or null | no |  |
| `employee_title` | string or null | no |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `leave_type` | string | yes |  |
| `start_date` | string | yes |  |
| `end_date` | string | yes |  |
| `days` | number | yes |  |
| `reason` | string or null | no |  |
| `status` | string | yes | pending \| approved \| rejected \| cancelled |
| `approval_request_id` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `approval` | Approval or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### LedgerEntry

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | integer | yes |  |
| `journal_id` | string | yes |  |
| `date` | string | yes |  |
| `account_code` | string | yes |  |
| `account_name` | string or null | no |  |
| `account_type` | string or null | no |  |
| `debit` | number | yes |  |
| `credit` | number | yes |  |
| `memo` | string or null | no |  |
| `source_type` | string | yes |  |
| `source_id` | string or null | no |  |
| `department` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### LoginIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `user_id` | string | yes |  |

### MappingIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `record_type` | string or null | no | invoices, expenses, employees, suppliers, customers, purchase_orders or budgets |
| `mapping` | map of string or null | no | field key -> column header; omit to auto-map |
| `sheet` | string or null | no |  |

### Message

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `conversation_id` | string | yes |  |
| `role` | string | yes | user \| assistant |
| `text` | string | yes |  |
| `blocks` | list of object | no |  |
| `run_id` | string or null | no |  |
| `attachments` | list of object | no |  |
| `meta` | object | no |  |
| `created_at` | string | yes |  |
| `run` | Run or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### MessageIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `text` | string | no |  |
| `page` | PageContext or null | no |  |
| `attachment_ids` | list of string | no |  |
| `answer` | Answer or null | no |  |

### Meta

Enumerations and reference lists the UI needs for filters and forms.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `departments` | list of object | yes |  |
| `periods` | list of map of string | yes |  |
| `invoice_statuses` | list of string | yes |  |
| `expense_statuses` | list of string | yes |  |
| `expense_categories` | list of string | yes |  |
| `revenue_categories` | list of string | yes |  |
| `leave_types` | list of string | yes |  |
| `po_statuses` | list of string | yes |  |
| `requisition_statuses` | list of string | yes |  |
| `task_statuses` | list of string | yes |  |
| `deal_stages` | list of string | yes |  |
| `candidate_stages` | list of string | yes |  |
| `document_types` | list of string | yes |  |
| `classifications` | list of string | yes |  |
| `approval_types` | map of string | yes |  |
| `roles` | list of map of string | yes |  |
| `risk_tiers` | list of string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ModelIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `provider` | string | yes |  |
| `model` | string or null | no |  |
| `api_key` | string or null | no |  |
| `base_url` | string or null | no |  |

### ModelStatus

Never contains a key: only ``configured`` and a masked tail per provider.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `engine` | string | yes | deterministic \| model |
| `configured` | boolean | yes |  |
| `active` | map of string or null | no |  |
| `label` | string | yes |  |
| `providers` | list of object | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ModelTest

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ok` | boolean | yes |  |
| `message` | string | yes |  |
| `latency_ms` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ModelTestIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `provider` | string | yes |  |
| `model` | string | yes |  |

### MonthPoint

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `month` | string | yes |  |
| `label` | string | yes |  |
| `revenue` | number | yes |  |
| `expenses` | number | yes |  |
| `net_profit` | number | yes |  |
| `partial` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Notification

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `title` | string | yes |  |
| `body` | string or null | no |  |
| `link` | string or null | no |  |
| `severity` | string | no |  |
| `read_at` | string or null | no |  |
| `created_at` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### NotificationList

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Notification | yes |  |
| `unread` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Ok

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ok` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### OnLeave

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `date` | string | yes |  |
| `count` | integer | yes |  |
| `items` | list of LeaveRequest | yes |  |
| `scope` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Onboarding

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of object | yes |  |
| `scope` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### OnboardingCreated

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `created` | integer | yes |  |
| `employee_id` | string | yes |  |
| `employee` | string | yes |  |
| `message` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Opening

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string or null | no |  |
| `title` | string | yes |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `location` | string or null | no |  |
| `status` | string | yes |  |
| `openings` | integer | no |  |
| `hiring_manager` | string or null | no |  |
| `opened_date` | string | yes |  |
| `target_date` | string or null | no |  |
| `candidates` | map of integer | no |  |
| `candidate_count` | integer | no |  |
| `days_open` | integer | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### OrderLineIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `item_id` | string or null | no |  |
| `description` | string or null | no |  |
| `quantity` | number | yes |  |
| `unit_price` | number or null | no | Defaults to the catalogue price for catalogue items. |

### OrderRequisitionIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `supplier_id` | string | yes |  |
| `quotation_id` | string or null | no |  |

### Organisation

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `departments` | list of object | yes |  |
| `tree` | list of object | yes |  |
| `headcount` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PageContext

Where the user is in the app, so the agent can use it as context.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `module` | string or null | no |  |
| `record_type` | string or null | no |  |
| `record_id` | string or null | no |  |

### Page_Approval_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Approval | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_AuditEntry_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of AuditEntry | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Candidate_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Candidate | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Customer_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Customer | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Deal_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Deal | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Document_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Document | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Employee_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Employee | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Expense_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Expense | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Invoice_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Invoice | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_LedgerEntry_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of LedgerEntry | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Requisition_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Requisition | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Supplier_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Supplier | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_Task_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Task | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Page_WorkflowRun_

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of WorkflowRun | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Payment

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `date` | string | yes |  |
| `amount` | number | yes |  |
| `direction` | string | yes |  |
| `method` | string or null | no |  |
| `reference` | string or null | no |  |
| `approval_request_id` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PaymentIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `amount` | number or null | no | Defaults to the open balance. |
| `date` | string or null | no |  |
| `method` | string | no |  |
| `reference` | string or null | no |  |

### PayrollRun

Simulated administrative record: nothing is paid.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `period` | string | yes |  |
| `pay_date` | string | yes |  |
| `status` | string | yes |  |
| `employee_count` | integer | yes |  |
| `gross_total` | number | yes |  |
| `employer_cost_total` | number | yes |  |
| `net_total` | number | yes |  |
| `simulated` | boolean | no |  |
| `by_department` | list of object or null | no |  |
| `payslips` | list of object or null | no | Only for callers with payroll.manage. |
| `note` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PayrollRunIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | string or null | no | YYYY-MM; defaults to the current month. |

### PayrollRuns

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of PayrollRun | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PayrollSummary

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `runs` | integer | yes |  |
| `gross_total` | number | yes |  |
| `employer_cost_total` | number | yes |  |
| `net_total` | number | yes |  |
| `monthly` | list of object | yes |  |
| `by_department` | list of object | yes |  |
| `simulated` | boolean | no |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Payslips

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of object | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PeriodInfo

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `key` | string | yes |  |
| `label` | string | yes |  |
| `start` | string | yes |  |
| `end` | string | yes |  |
| `previous_start` | string | yes |  |
| `previous_end` | string | yes |  |
| `previous_label` | string | yes |  |
| `to_date` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PermissionMatrix

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `permissions` | list of object | yes |  |
| `roles` | list of object | yes |  |
| `constraints` | object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Pipeline

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `openings` | list of Opening | yes |  |
| `open_positions` | integer | yes |  |
| `stages` | list of object | yes |  |
| `candidates` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Policy

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `request_type` | string | yes |  |
| `type_label` | string | yes |  |
| `name` | string | yes |  |
| `min_amount` | number | no |  |
| `max_amount` | number or null | no |  |
| `approver_roles` | list of string | no |  |
| `approver_role_names` | list of string | no |  |
| `active` | boolean | no |  |
| `rule` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PolicyChangeIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string or null | no |  |
| `min_amount` | number or null | no |  |
| `max_amount` | number or null | no |  |
| `approver_roles` | list of string or null | no |  |
| `active` | boolean or null | no |  |

### PolicyChangeOutcome

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `outcome` | string | yes |  |
| `message` | string | yes |  |
| `approval` | Approval | yes |  |
| `policy` | Policy | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ProcurementOverview

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `purchase_orders` | list of object | yes |  |
| `open_purchase_orders` | integer | yes |  |
| `requisitions` | list of object | yes |  |
| `overdue_deliveries` | integer | yes |  |
| `suppliers` | integer | yes |  |
| `spend` | object | yes |  |
| `contracts_expiring` | list of object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Project

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `code` | string | yes |  |
| `name` | string | yes |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `lead_id` | string or null | no |  |
| `lead` | string or null | no |  |
| `sponsor` | string or null | no |  |
| `status` | string | yes |  |
| `health` | string | yes | on_track \| at_risk \| delayed \| completed \| planned \| on_hold \| cancelled |
| `start_date` | string | yes |  |
| `end_date` | string | yes |  |
| `forecast_end_date` | string or null | no |  |
| `progress_pct` | integer | no |  |
| `days_late` | integer | no |  |
| `stale` | boolean | no |  |
| `days_since_update` | integer or null | no |  |
| `tasks_total` | integer | no |  |
| `tasks_done` | integer | no |  |
| `tasks_open` | integer | no |  |
| `tasks_overdue` | integer | no |  |
| `tasks_blocked` | integer | no |  |
| `budget` | number or null | no | Null without projects.read_all. |
| `actual_cost` | number or null | no |  |
| `budget_used_pct` | number or null | no |  |
| `over_budget` | boolean or null | no |  |
| `financials_visible` | boolean | no |  |
| `description` | string or null | no |  |
| `last_update_at` | string or null | no |  |
| `last_update_note` | string or null | no |  |
| `simulated` | boolean | no |  |
| `milestones` | list of object or null | no |  |
| `tasks` | list of object or null | no |  |
| `tasks_scope` | string or null | no |  |
| `allocations` | list of object or null | no |  |
| `can_manage` | boolean or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ProjectList

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Project | yes |  |
| `total` | integer | yes |  |
| `by_health` | map of integer | yes |  |
| `active` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ProjectPatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `status` | string or null | no |  |
| `forecast_end_date` | string or null | no |  |
| `actual_cost` | number or null | no |  |
| `note` | string or null | no |  |

### PurchaseOrder

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `supplier_id` | string | yes |  |
| `supplier` | string or null | no |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `title` | string | yes |  |
| `category` | string or null | no |  |
| `order_date` | string | yes |  |
| `expected_date` | string or null | no |  |
| `status` | string | yes | draft \| pending_approval \| approved \| issued \| partially_received \| received \| rejected \| cancelled |
| `net` | number | yes |  |
| `vat` | number | yes |  |
| `total` | number | yes |  |
| `payment_terms` | string or null | no |  |
| `approval_request_id` | string or null | no |  |
| `created_by` | string or null | no |  |
| `created_by_name` | string or null | no |  |
| `issued_at` | string or null | no |  |
| `transmitted_via` | string or null | no | Connector that confirmed transmission; null = none. |
| `transmission_note` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `lines` | list of object or null | no |  |
| `deliveries` | list of object or null | no |  |
| `approval` | Approval or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PurchaseOrderIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `supplier_id` | string | yes |  |
| `lines` | list of OrderLineIn | yes |  |
| `title` | string or null | no |  |
| `department_id` | string or null | no |  |
| `expected_date` | string or null | no |  |
| `quotation_id` | string or null | no |  |
| `requisition_id` | string or null | no |  |
| `category` | string or null | no |  |
| `notes` | string or null | no |  |

### PurchaseOrderPage

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of PurchaseOrder | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| `by_status` | list of object | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### PurchaseOrderPatch

Editable fields of a draft. There is deliberately no ``status`` field.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string or null | no |  |
| `notes` | string or null | no |  |
| `payment_terms` | string or null | no |  |
| `expected_date` | string or null | no |  |
| `lines` | list of OrderLineIn or null | no |  |

### Quotation

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `supplier_id` | string | yes |  |
| `supplier` | string | yes |  |
| `title` | string | yes |  |
| `date` | string | yes |  |
| `valid_until` | string | yes |  |
| `valid` | boolean | yes |  |
| `delivery_days` | integer | yes |  |
| `payment_terms` | string | yes |  |
| `payment_terms_days` | integer | yes |  |
| `warranty_months` | integer or null | no |  |
| `status` | string | yes |  |
| `total` | number | yes |  |
| `unit_price` | number or null | no |  |
| `quantity` | number or null | no |  |
| `item_id` | string or null | no |  |
| `quality_rating` | number or null | no |  |
| `reliability` | number or null | no |  |
| `lines` | list of object | no |  |
| `simulated` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ReceiveIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `actual_date` | string or null | no |  |
| `quality_ok` | boolean | no |  |
| `note` | string or null | no |  |

### Reply

The JSON (non-streaming) result of sending a message.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `conversation_id` | string | yes |  |
| `message` | Message | yes |  |
| `run` | Run | yes |  |
| `events` | list of string | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Requisition

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `requester_id` | string | yes |  |
| `requester` | string or null | no |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| `title` | string | yes |  |
| `justification` | string or null | no |  |
| `needed_by` | string or null | no |  |
| `status` | string | yes | draft \| pending_approval \| approved \| rejected \| converted \| cancelled |
| `total` | number | yes |  |
| `approval_request_id` | string or null | no |  |
| `po_id` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `created_at` | string | yes |  |
| `lines` | list of object or null | no |  |
| `approval` | Approval or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### RequisitionIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string or null | no |  |
| `lines` | list of OrderLineIn | yes |  |
| `justification` | string or null | no |  |
| `needed_by` | string or null | no |  |

### ResetResult

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `reset` | boolean | yes |  |
| `reference_date` | string | yes |  |
| `message` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### RoleIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `role` | string | yes |  |

### RolePermissionsIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `permissions` | list of string | yes |  |

### Run

One request through the nine stages.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `conversation_id` | string | yes |  |
| `request_text` | string | yes |  |
| `status` | string | yes | completed \| needs_input \| awaiting_confirmation \| awaiting_approval \| denied \| failed \| cancelled \| running |
| `outcome` | string or null | no |  |
| `intent` | string or null | no |  |
| `confidence` | number or null | no |  |
| `engine` | string | yes | deterministic \| model |
| `engine_label` | string | yes |  |
| `model` | string or null | no |  |
| `stages` | list of Stage | yes |  |
| `plan` | list of object | yes |  |
| `tools` | list of ToolCall | yes |  |
| `blocks` | list of object | yes | Result blocks; see docs/AGENT.md for each type. |
| `reply` | string | yes |  |
| `confirmation` | Confirmation or null | no |  |
| `approval_request_id` | string or null | no |  |
| `approval_status` | string or null | no |  |
| `approval` | object or null | no |  |
| `suggestions` | list of string | no |  |
| `data_accessed` | map of integer | no |  |
| `notes` | list of string | no |  |
| `created_at` | string | yes |  |
| `completed_at` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### RunIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `record` | string or null | no | Id, number or name of the record to run on (e.g. BILL-2026-0003). |

### RunResult

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `run` | Run | yes |  |
| `message` | Message | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SalaryChangeIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `new_salary` | number | yes |  |
| `reason` | string or null | no |  |

### SalesPipeline

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `stages` | list of object | yes |  |
| `open_deals` | integer | yes |  |
| `open_value` | number | yes |  |
| `weighted_value` | number | yes |  |
| `won_12_months` | integer | yes |  |
| `won_value_12_months` | number | yes |  |
| `win_rate_pct` | number or null | no |  |
| `can_manage` | boolean | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SearchResults

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `query` | string | yes |  |
| `groups` | list of object | yes |  |
| `total` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SessionInfo

Who is signed in, the active company and the permission keys the UI may use to shape itself.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `user` | UserInfo | yes |  |
| `company` | CompanyBrief | yes |  |
| `companies` | list of CompanyBrief | yes |  |
| `permissions` | list of string | yes |  |
| `today` | string | yes |  |
| `reference_date` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SettingsIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `direction` | string or null | no | inbound \| outbound \| both |
| `frequency` | string or null | no | manual \| hourly \| daily \| weekly (stored; sync is on demand) |
| `record_types` | list of string or null | no |  |
| `events` | list of string or null | no |  |

### SpendAnalysis

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `spend` | number | yes |  |
| `previous_spend` | number | yes |  |
| `change_pct` | number or null | no |  |
| `orders` | integer | yes |  |
| `by_category` | list of object | yes |  |
| `by_supplier` | list of object | yes |  |
| `by_department` | list of object | yes |  |
| `monthly` | list of object | yes |  |
| `note` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Stage

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `index` | integer | yes |  |
| `key` | string | yes |  |
| `name` | string | yes |  |
| `status` | string | yes | ok \| skipped \| failed \| blocked \| waiting \| running |
| `detail` | string | yes |  |
| `duration_ms` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### StageIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `stage` | string | yes |  |

### Subscription

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `direction` | string | yes | inbound \| outbound |
| `connector` | string | yes |  |
| `name` | string | yes |  |
| `url` | string or null | no |  |
| `events` | list of string | yes |  |
| `active` | boolean | yes |  |
| `verified` | boolean | yes |  |
| `verified_at` | string or null | no |  |
| `last_status` | string or null | no |  |
| `secret_hint` | string | yes |  |
| `secret` | string or null | no | Returned only when created or rotated. |
| `endpoint` | string or null | no | Inbound: the path other systems post to. |
| `token_header` | string or null | no |  |
| `created_at` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SubscriptionIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `direction` | string | yes | inbound \| outbound |
| `name` | string | yes |  |
| `url` | string or null | no | Outbound: where events are delivered. |
| `events` | list of string | no |  |

### Subscriptions

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Subscription | yes |  |
| `outbound_events` | list of string | yes |  |
| `inbound_events` | list of map of string | yes |  |
| `signature` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Suggestions

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `module` | string | yes |  |
| `suggestions` | list of object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Supplier

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `country` | string or null | no |  |
| `city` | string or null | no |  |
| `category` | string or null | no |  |
| `supplies` | string or null | no |  |
| `quality_rating` | number | yes |  |
| `reliability` | number | yes |  |
| `payment_terms` | string | yes |  |
| `payment_terms_days` | integer | yes |  |
| `lead_time_days` | integer or null | no |  |
| `defect_rate` | number or null | no |  |
| `preferred` | boolean | no |  |
| `contract_end_date` | string or null | no |  |
| `contract_days_left` | integer or null | no |  |
| `notes` | string or null | no |  |
| `source` | string | no |  |
| `simulated` | boolean | no |  |
| `performance` | object | no |  |
| `open_orders` | list of object or null | no |  |
| `recent_deliveries` | list of object or null | no |  |
| `spend_12_months` | number or null | no |  |
| `invoices` | object or null | no | Open invoice exposure; null without finance access. |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SupplierIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `country` | string or null | no |  |
| `city` | string or null | no |  |
| `category` | string or null | no |  |
| `supplies` | string or null | no |  |
| `quality_rating` | number or null | no |  |
| `reliability` | number or null | no |  |
| `payment_terms_days` | integer or null | no |  |
| `lead_time_days` | integer or null | no |  |
| `contact_name` | string or null | no |  |
| `contact_email` | string or null | no |  |
| `notes` | string or null | no |  |

### SupplierPerformance

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of Supplier | yes |  |
| `suppliers_without_deliveries` | integer | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SwitchCompanyIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `company_id` | string | yes |  |

### SyncOutcome

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ok` | boolean | yes |  |
| `simulated` | boolean | yes |  |
| `message` | string | yes |  |
| `created` | map of integer | no |  |
| `run` | SyncRun | yes |  |
| `batch` | object or null | no | The staged import to map and commit (real syncs). |
| `integration` | Integration | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SyncRun

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `connector` | string | yes |  |
| `connector_name` | string or null | no |  |
| `mode` | string | yes | real \| simulated |
| `simulated` | boolean | no |  |
| `action` | string | yes |  |
| `status` | string | yes |  |
| `records_read` | integer | no |  |
| `records_created` | integer | no |  |
| `records_skipped` | integer | no |  |
| `message` | string or null | no |  |
| `triggered_by` | string or null | no |  |
| `batch_id` | string or null | no |  |
| `started_at` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### SystemInfo

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `version` | string | yes |  |
| `schema_version` | integer | yes |  |
| `data_folder` | string | yes |  |
| `today` | string | yes |  |
| `reference_date` | string | yes |  |
| `records` | map of integer | yes |  |
| `engine` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Task

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `title` | string | yes |  |
| `description` | string or null | no |  |
| `project_id` | string or null | no |  |
| `project` | string or null | no |  |
| `project_code` | string or null | no |  |
| `assignee_id` | string or null | no |  |
| `assignee` | string or null | no |  |
| `status` | string | yes | todo \| in_progress \| blocked \| done |
| `priority` | string | no |  |
| `due_date` | string or null | no |  |
| `estimate_hours` | number | no |  |
| `blocked_by` | string or null | no |  |
| `blocked_by_number` | string or null | no |  |
| `blocked_reason` | string or null | no |  |
| `overdue` | boolean | no |  |
| `days_overdue` | integer | no |  |
| `simulated` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### TaskIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string | yes |  |
| `project_id` | string or null | no |  |
| `assignee_id` | string or null | no |  |
| `due_date` | string or null | no |  |
| `priority` | string | no |  |
| `description` | string or null | no |  |
| `estimate_hours` | number or null | no |  |

### TaskPatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `status` | string or null | no |  |
| `blocked_reason` | string or null | no |  |
| `title` | string or null | no |  |
| `description` | string or null | no |  |
| `priority` | string or null | no |  |
| `assignee_id` | string or null | no |  |
| `due_date` | string or null | no |  |
| `estimate_hours` | number or null | no |  |

### TestResult

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `ok` | boolean | yes |  |
| `message` | string | yes |  |
| `delivery` | enterpriseos__api__integrations__Delivery | yes |  |
| `subscription` | Subscription | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### TitleIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string | yes |  |

### ToolCall

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `title` | string | yes |  |
| `module` | string | yes |  |
| `risk` | string | yes | read \| low \| medium \| high |
| `args` | object | yes |  |
| `status` | string | yes | planned \| started \| executed \| previewed \| denied \| failed |
| `result_status` | string or null | no | executed \| drafted \| submitted_for_approval \| auto_approved \| simulated \| not_connected \| info |
| `summary` | string | no |  |
| `duration_ms` | integer | no |  |
| `checks` | list of object | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ToolCatalogue

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `tools` | list of object | yes |  |
| `permitted` | integer | yes |  |
| `total` | integer | yes |  |
| `risk_tiers` | list of string | yes |  |
| `stages` | list of object | yes |  |
| `engine` | object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### TrialBalance

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `period` | PeriodInfo | yes |  |
| `accounts` | list of object | yes |  |
| `totals` | map of number | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### UndoResult

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `batch` | ImportBatch | yes |  |
| `removed` | map of integer | yes |  |
| `approval_requests_removed` | integer | no |  |
| `message` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### UserInfo

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `email` | string | yes |  |
| `title` | string or null | no |  |
| `role` | string | yes |  |
| `role_name` | string | yes |  |
| `employee_id` | string or null | no |  |
| `department_id` | string or null | no |  |
| `department` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### ValidationError

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `loc` | list of string or integer | yes |  |
| `msg` | string | yes |  |
| `type` | string | yes |  |
| `input` | any | no |  |
| `ctx` | object | no |  |

### VoidIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `reason` | string or null | no |  |

### WeeklyReport

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `title` | string | yes |  |
| `start` | string | yes |  |
| `end` | string | yes |  |
| `generated_at` | string | yes |  |
| `tasks` | object | yes |  |
| `deliveries` | object | yes |  |
| `approvals` | object | yes |  |
| `projects` | object | yes |  |
| `bottlenecks` | list of object | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Widget

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `allowed` | boolean | yes |  |
| `data` | any or null | no |  |
| `reason` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### Workflow

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `description` | string or null | no |  |
| `template_key` | string or null | no |  |
| `category` | string | yes |  |
| `trigger_event` | string or null | no |  |
| `trigger_label` | string | yes |  |
| `subject` | string or null | no | Record type the workflow runs on, if any. |
| `subject_label` | string or null | no |  |
| `steps` | list of string | yes |  |
| `active` | boolean | yes |  |
| `can_run` | boolean | yes |  |
| `can_manage` | boolean | yes |  |
| `run_count` | integer | no |  |
| `failed_count` | integer | no |  |
| `waiting_count` | integer | no |  |
| `last_status` | string or null | no |  |
| `last_run_at` | string or null | no |  |
| `graph` | Graph or null | no |  |
| `recent_runs` | list of WorkflowRun or null | no |  |
| `created_by` | string or null | no |  |
| `created_at` | string | yes |  |
| `updated_at` | string | yes |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### WorkflowIn

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string or null | no |  |
| `description` | string or null | no |  |
| `category` | string or null | no | finance \| hr \| procurement \| general |
| `graph` | Graph or null | no |  |
| `template_key` | string or null | no | Start from one of the seven templates. |
| `active` | boolean or null | no |  |

### WorkflowPatch

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string or null | no |  |
| `description` | string or null | no |  |
| `category` | string or null | no |  |
| `graph` | Graph or null | no |  |
| `active` | boolean or null | no |  |

### WorkflowRun

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |
| `category` | string | yes |  |
| `status` | string | yes | running \| completed \| failed \| waiting_approval \| rejected |
| `trigger` | string | yes | manual or event:<name> |
| `subject_type` | string or null | no |  |
| `subject_id` | string or null | no |  |
| `subject_label` | string or null | no |  |
| `started_by` | string or null | no |  |
| `started_by_name` | string or null | no |  |
| `current_node` | string or null | no |  |
| `waiting_approval_id` | string or null | no |  |
| `error` | string or null | no |  |
| `summary` | string | yes |  |
| `restricted` | boolean | yes | True when the caller may see only the name and status of this run. |
| `source` | string | yes |  |
| `started_at` | string | yes |  |
| `finished_at` | string or null | no |  |
| `context` | object or null | no | Values produced by the steps (hidden if restricted). |
| `steps` | list of object or null | no | Run detail only: {position, node_id, node_type, label, action, status: completed \| failed \| waiting \| rejected, output, error, started_at, duration_ms} |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### enterpriseos__api__integrations__Delivery

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `subscription_id` | string | yes |  |
| `subscription` | string or null | no |  |
| `direction` | string | yes |  |
| `event` | string | yes |  |
| `status` | string | yes | pending \| delivered \| failed \| received \| rejected |
| `status_code` | integer or null | no |  |
| `attempts` | integer | no |  |
| `error` | string or null | no |  |
| `duration_ms` | integer or null | no |  |
| `payload` | object | no |  |
| `result` | object or null | no |  |
| `created_at` | string | yes |  |
| `delivered_at` | string or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### enterpriseos__api__schemas__Delivery

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `id` | string | yes |  |
| `number` | string | yes |  |
| `po_id` | string or null | no |  |
| `po_number` | string or null | no |  |
| `supplier_id` | string | yes |  |
| `supplier` | string or null | no |  |
| `description` | string or null | no |  |
| `expected_date` | string | yes |  |
| `actual_date` | string or null | no |  |
| `status` | string | yes |  |
| `state` | string | yes | scheduled \| in_transit \| overdue \| delivered \| delivered_late (computed) |
| `days_late` | integer | no |  |
| `quality_ok` | boolean or null | no |  |
| `note` | string or null | no |  |
| `simulated` | boolean | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### enterpriseos__api__schemas__Page_Delivery___1

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of enterpriseos__api__schemas__Delivery | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |

### enterpriseos__api__schemas__Page_Delivery___2

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `items` | list of enterpriseos__api__integrations__Delivery | yes |  |
| `total` | integer | yes |  |
| `page` | integer | no |  |
| `page_size` | integer | no |  |
| `totals` | map of number or null | no |  |
| *(more)* | any | no | Further fields of the underlying record are passed through. |
