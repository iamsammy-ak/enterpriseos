# EnterpriseOS agent reference

Generated from the tool registry by `enterpriseos docs`. Do not edit by hand.

The agent turns a request into typed tool calls. With no language model connected it is a deterministic
engine: rules recognise the request, tools compute the answer from the records, and the reply is written
from the tool results. A connected model may plan (choose tools and arguments) and phrase the reply; the
tools still run in code, under the signed-in user's permissions, and a reply that cites a figure or record
number missing from the results is replaced by the deterministic text.

Every tool calls the same services as the UI as the signed-in user, so the agent can never do more than
that user. Requests it cannot map to a tool with enough confidence are declined, not guessed.

## Stages

Each request passes nine recorded stages:

1. **Intent recognition** (`intent`)
2. **Context retrieval** (`context`)
3. **Permission validation** (`permission`)
4. **Action planning** (`plan`)
5. **Tool selection** (`tools`)
6. **Execution** (`execution`)
7. **Result verification** (`verification`)
8. **Audit logging** (`audit`)
9. **Natural-language response** (`response`)

## Risk tiers

| Tier | What | Default behaviour |
| --- | --- | --- |
| `read` | Queries and reports | Runs immediately if the user holds the permission. |
| `low` | Drafts and self-service: draft requisition, own leave request, task, report | Executes and reports. An administrator can switch this tier to ask first. |
| `medium` | Creates an obligation or changes shared records: submit requisition, create invoice, record expense, import data, run workflow | Shows an action preview and waits for confirmation. An administrator can switch this tier to execute directly. |
| `high` | Purchase orders, payments, budget changes, approval decisions | Always a confirmation, and the approval chain from the policy. Not configurable. The agent never approves on behalf of the requester. |

## Stream events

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

## Result blocks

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

## Tools (65)

| Tool | Module | Risk | Permission (any one) | What it does |
| --- | --- | --- | --- | --- |
| `approvals.decide` | approvals | high | approvals.decide | Decides the current step of an approval request as the caller. Only possible when the policy names the caller's role for that step, never for the caller's own request, and always after an explicit confirmation. |
| `approvals.my_queue` | approvals | read | approvals.decide | Approval requests whose current step the caller may decide. |
| `approvals.request_status` | approvals | read | approvals.request | Where an approval request stands: its step chain, who decided and who it waits for. Without a reference: the caller's own requests. |
| `cross.department_scorecards` | cross | read | operations.read | One row per department across HR, finance, projects and approvals, as far as the caller may see each part. |
| `cross.headcount_vs_revenue` | cross | read | finance.read | Joins HR and finance: headcount and revenue per quarter with their growth rates and revenue per employee. |
| `cross.recruitment_vs_budget` | cross | read | finance.read or finance.dept.read | Joins recruitment (agency invoices, recruitment expenses, hires, open positions) with the quarterly budget: how far recruitment spend is over or under, what drives it, and its effect on the HR and company budgets. |
| `cross.supplier_risk` | cross | read | procurement.read | Joins procurement and finance: suppliers that have deliveries overdue and invoices unpaid at the same time, with contract end dates. |
| `documents.process_invoice` | documents | medium | finance.manage | Reads supplier, number, dates and totals from an invoice-like document with rules, shows them for review and creates a draft supplier invoice on confirmation. |
| `documents.search` | documents | read | documents.read | Documents the caller may read whose title or text contains the words. |
| `finance.ageing` | finance | read | finance.read or finance.ap_po.read | Open balances by age bucket (not due, 1-30, 31-60, 61-90, over 90 days) and by counterparty. |
| `finance.budget_vs_actual` | finance | read | finance.read or finance.dept.read | Compares actual spend (posted supplier invoices plus approved expenses) with the quarterly budget per department and budget line. |
| `finance.create_invoice` | finance | medium | finance.manage | Creates a draft customer (AR) or supplier (AP) invoice. |
| `finance.department_spending` | finance | read | finance.read or finance.dept.read | Operating spend per department and category for a period, with the previous period. |
| `finance.financial_report` | finance | low | finance.read | Management report computed from live records: profit and loss with variance, budget against actual, receivables and payables ageing. Downloadable as Markdown and Excel. |
| `finance.list_expenses` | finance | read | expenses.submit or finance.dept.read or finance.read | Expenses the caller may see (own, own department, or all for finance). |
| `finance.list_invoices` | finance | read | finance.read or finance.ap_po.read | Invoices filtered by type, status, period and counterparty. For unpaid invoices the period is the month or quarter they fall due in. |
| `finance.overview` | finance | read | finance.read | Revenue, expenses, net profit and margin for a period from the ledger, with the previous period. |
| `finance.record_expense` | finance | medium | expenses.submit | Records an own expense and submits it. Up to the policy limit it is approved automatically; above it the approval chain decides. |
| `finance.record_payment` | finance | high | finance.manage | Records a payment against an invoice (internal record only: no bank transfer). A supplier payment goes to the approval chain first. |
| `finance.set_budget` | finance | high | finance.manage | Proposes a budget line for a department, category and quarter. High risk: it is applied only after the approval chain approves it. |
| `finance.trial_balance` | finance | read | finance.read | Movement and balance per ledger account for a period. |
| `finance.update_invoice_status` | finance | medium | finance.manage | Posts a draft invoice to the ledger, or voids an unpaid invoice. |
| `hr.attendance_report` | hr | low | hr.self or hr.records.read | Attendance summary per department and employee for a period (default: this month), within the caller's scope. |
| `hr.employee_lookup` | hr | read | directory.read | An employee's profile. Salary, personal data and leave data appear only if the caller is permitted to see them; otherwise they are listed as restricted. |
| `hr.headcount` | hr | read | directory.read | Active employees by department and location, and joiners and leavers per quarter. |
| `hr.leave_balance` | hr | read | hr.self | The caller's annual leave entitlement, days used, pending and remaining. |
| `hr.list_employees` | hr | read | directory.read | The employee directory (name, title, department, location), optionally for one department. |
| `hr.list_leave` | hr | read | hr.self or hr.records.read | Leave requests by status, within the caller's scope. |
| `hr.my_payslips` | hr | read | hr.self | The caller's own payslips (simulated administrative records). |
| `hr.new_joiners` | hr | read | directory.read | Employees who joined in a period, by department, with the previous period for comparison. |
| `hr.on_leave` | hr | read | hr.self or hr.records.read | People whose approved leave covers a day (today by default), within what the caller may see: everyone for HR, the own department for managers, only oneself otherwise. |
| `hr.onboarding_status` | hr | read | hr.self or hr.records.read | Onboarding checklists of recent joiners, within the caller's scope. |
| `hr.payroll_summary` | hr | read | payroll.read | Payroll totals by month and department. Payroll is a simulated administrative module: the runs are records only and nothing is paid. |
| `hr.recruitment_pipeline` | hr | read | hr.records.read or hr.team.read | Open positions and candidates by stage (own department's openings for managers). |
| `hr.request_leave` | hr | low | hr.self | Requests leave for the caller. The request goes to the department manager for approval. |
| `integrations.import_file` | integrations | medium | imports.finance or imports.hr or imports.procurement | Imports an uploaded CSV or Excel file: detects the record type from the headers, proposes a column mapping, validates every row, and imports on confirmation. Undoable as a batch. |
| `integrations.status` | integrations | read | integrations.view | Which integrations are connected (a real check succeeded), simulated (demo fixture data) or not connected, with the last synchronisation. |
| `knowledge.ask` | knowledge | read | knowledge.ask | Asks the connected knowledge layer (CompanyBrain) a question about policies, decisions and documents on behalf of the caller, and shows its answer with citations. Says so plainly when CompanyBrain is not connected. |
| `operations.bottlenecks` | operations | read | operations.read | Where work is stuck: blocked tasks, overdue deliveries by supplier, slow approvals, stale projects, overdue task clusters and over-allocated people. |
| `operations.delayed_projects` | operations | read | projects.read | Projects whose forecast or current date is past the planned deadline, and projects with no update for 45 days or more. |
| `operations.kpis` | operations | read | operations.read | On-time delivery rate, overdue tasks, approval cycle time and project health, each with the counts behind it. |
| `operations.weekly_report` | operations | low | operations.read | The last seven days of operations: tasks, deliveries, approvals, project changes and bottlenecks. Downloadable as Markdown and Excel. |
| `platform.attention` | platform | read | agent.use | A personal list computed from records: approvals to decide, own pending requests, own overdue tasks, and role-specific queues. |
| `platform.capabilities` | platform | read | agent.use | Lists the capabilities available to the caller's role, with example requests. |
| `procurement.compare_quotations` | procurement | read | procurement.read | Compares quotations on price, delivery time, quality rating, payment terms and supplier reliability with a weighted score, and recommends one with the reasons. |
| `procurement.create_purchase_order` | procurement | high | procurement.manage or procurement.po.prepare | Prepares a purchase order from the best valid quotation for an item, from a named quotation, or from an approved requisition, and submits it for approval. It is never issued before approval. |
| `procurement.create_requisition` | procurement | low | procurement.requisition | Creates a draft purchase requisition for a catalogue item for the caller. A draft orders nothing; submitting it is a separate step. |
| `procurement.issue_purchase_order` | procurement | high | procurement.manage | Records an approved purchase order as issued. EnterpriseOS does not claim a transmission to the supplier unless a connector confirmed it. |
| `procurement.list_purchase_orders` | procurement | read | procurement.read or procurement.dept.read | Purchase orders by status. 'pending' means not yet completed: awaiting approval, approved, issued or partially received. |
| `procurement.list_quotations` | procurement | read | procurement.read | Quotations by supplier or item. |
| `procurement.list_requisitions` | procurement | read | procurement.requisition or procurement.read | Purchase requisitions the caller may see (own, own department, or all for procurement). |
| `procurement.list_suppliers` | procurement | read | procurement.read | The supplier directory. |
| `procurement.overdue_deliveries` | procurement | read | procurement.read | Deliveries that have missed their expected date and have not arrived. |
| `procurement.spend_analysis` | procurement | read | procurement.read | Committed procurement spend (approved, issued and received purchase orders) by category, supplier and month, against the like-for-like previous period. |
| `procurement.submit_requisition` | procurement | medium | procurement.requisition | Submits an own draft requisition. The policy approves small ones automatically; the others go to the department manager. |
| `procurement.supplier_performance` | procurement | read | procurement.read | Suppliers ranked by on-time delivery rate, from the weakest. |
| `procurement.supplier_profile` | procurement | read | procurement.read | A supplier's profile: delivery performance, open orders, spend and (where permitted) open invoices. |
| `projects.create_task` | projects | low | projects.read | Creates a task assigned to the caller, optionally in a project. |
| `projects.resource_allocation` | projects | read | projects.read | Who is allocated to which project and who is allocated above 100%. |
| `projects.status` | projects | read | projects.read | Status of one project (progress, health, deadline, open and blocked tasks) or the list of all projects. Budget and cost only for callers allowed to see them. |
| `projects.tasks_due` | projects | read | projects.read | Open tasks: the caller's own by default, or all tasks of a project for managers. |
| `sales.customer_summary` | sales | read | sales.read or sales.manage | A customer's revenue, open deals and receivables, or the customer list ranked by revenue. |
| `sales.pipeline` | sales | read | sales.read or sales.manage | Deals by stage, open and weighted value, win rate and the forecast by expected close month. |
| `workflows.run` | workflows | medium | workflows.manage or workflows.run.finance or workflows.run.hr or workflows.run.procurement | Runs a workflow now, optionally on a record, as the caller. Steps call the same services, so permissions and approvals apply. |
| `workflows.status` | workflows | read | workflows.view | The workflows, whether they are active, and their recent runs including failures. |

Department-scoped permissions are checked again by the service: for example `procurement.po.prepare` only works for members of the Procurement department.

## Tool details

### `approvals.decide`: Approve or reject a request

Decides the current step of an approval request as the caller. Only possible when the policy names the caller's role for that step, never for the caller's own request, and always after an explicit confirmation.

- Module: approvals. Risk tier: **high**. Permission: approvals.decide.
- Opens: `/approvals`
- Plan shown to the user: (1) Find the request. (2) Check that the current step is yours to decide. (3) Show the decision for confirmation. (4) Record your decision. (5) Re-read the request to verify.
- Arguments: `reference`: Approval number (APR-...) or the number of the record to decide; `decision`: approve or reject; `comment` (optional): Required when rejecting
- Example requests: "Approve PO-2026-0071"; "Reject APR-2026-0044 because the quote has expired"; "Approve the leave request LV-2026-0143"

### `approvals.my_queue`: Requests waiting for my decision

Approval requests whose current step the caller may decide.

- Module: approvals. Risk tier: **read**. Permission: approvals.decide.
- Opens: `/approvals`
- Plan shown to the user: (1) Read pending requests where the policy names your role for the current step.
- Example requests: "What do I need to approve?"; "Show my approvals"; "Anything waiting for my sign-off?"

### `approvals.request_status`: Status of a request

Where an approval request stands: its step chain, who decided and who it waits for. Without a reference: the caller's own requests.

- Module: approvals. Risk tier: **read**. Permission: approvals.request.
- Opens: `/approvals`
- Plan shown to the user: (1) Find the request. (2) Read its approval chain.
- Arguments: `reference` (optional): Approval number (APR-...) or the number of the record (PO-, PR-, EXP-, LV-); omit for all own requests
- Example requests: "What is the status of PR-2026-0044?"; "Where is my leave request?"; "Has PO-2026-0071 been approved?"

### `cross.department_scorecards`: Department scorecards

One row per department across HR, finance, projects and approvals, as far as the caller may see each part.

- Module: cross. Risk tier: **read**. Permission: operations.read.
- Opens: `/operations`
- Plan shown to the user: (1) Count headcount, joiners and people on leave per department. (2) Read project and task figures. (3) Add budget use where you may see it.
- Example requests: "How are the departments performing?"; "Department scorecards"; "Compare department performance"

### `cross.headcount_vs_revenue`: Headcount growth against revenue growth

Joins HR and finance: headcount and revenue per quarter with their growth rates and revenue per employee.

- Module: cross. Risk tier: **read**. Permission: finance.read.
- Opens: `/hr`
- Plan shown to the user: (1) Identify the HR and finance modules. (2) Count employees at the end of each quarter. (3) Sum revenue per quarter from the ledger. (4) Compute both growth rates. (5) Verify the latest quarter's revenue against the invoices.
- Example requests: "Compare employee headcount growth with revenue growth."; "Is revenue growing faster than the team?"; "Revenue per employee by quarter"

### `cross.recruitment_vs_budget`: Recruitment spend against the budget

Joins recruitment (agency invoices, recruitment expenses, hires, open positions) with the quarterly budget: how far recruitment spend is over or under, what drives it, and its effect on the HR and company budgets.

- Module: cross. Risk tier: **read**. Permission: finance.read or finance.dept.read.
- Opens: `/finance/budgets`
- Plan shown to the user: (1) Identify the HR and finance modules. (2) Sum recruitment agency invoices and recruitment expenses. (3) Read the recruitment budget of the quarter. (4) Compute the overrun and what drives it. (5) Show the effect on the HR and company budgets. (6) Verify the spend with a second query.
- Arguments: `period` (optional): A quarter: this_quarter (default), last_quarter or YYYY-Qn
- Example requests: "Show me how recruitment expenditure has affected our quarterly budget."; "Is hiring over budget?"; "What do agency fees do to the HR budget?"

### `cross.supplier_risk`: Suppliers with overdue deliveries and outstanding invoices

Joins procurement and finance: suppliers that have deliveries overdue and invoices unpaid at the same time, with contract end dates.

- Module: cross. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/suppliers`
- Plan shown to the user: (1) Identify the procurement and finance modules. (2) Find suppliers with deliveries past their date. (3) Find suppliers with unpaid invoices you may see. (4) Intersect the two lists. (5) Verify the count with a second query.
- Example requests: "Identify suppliers with overdue deliveries and outstanding invoices."; "Which vendors are late and still owed money?"; "Supplier risk overview"

### `documents.process_invoice`: Create an invoice from a document

Reads supplier, number, dates and totals from an invoice-like document with rules, shows them for review and creates a draft supplier invoice on confirmation.

- Module: documents. Risk tier: **medium**. Permission: finance.manage.
- Opens: `/documents`
- Plan shown to the user: (1) Store the document in Documents. (2) Extract supplier, number, dates and totals with rules. (3) Show the extracted values for review. (4) Create the draft supplier invoice. (5) Link the document to the invoice.
- Arguments: `document_id`: Uploaded document to read the invoice from
- Example requests: "Process the attached invoice"; "Create the supplier invoice from this document"; "Book this bill"
- Needs an attached document (`POST /api/agent/attachments`, then send its id in `attachment_ids`).

### `documents.search`: Search documents

Documents the caller may read whose title or text contains the words.

- Module: documents. Risk tier: **read**. Permission: documents.read.
- Opens: `/documents`
- Plan shown to the user: (1) Search titles and readable text. (2) Leave out documents your classification level does not allow.
- Arguments: `q`: Words to look for in titles and text
- Example requests: "Find the Helvetia supply agreement"; "Search documents for remote working"; "Find the travel policy document"

### `finance.ageing`: Receivables or payables ageing

Open balances by age bucket (not due, 1-30, 31-60, 61-90, over 90 days) and by counterparty.

- Module: finance. Risk tier: **read**. Permission: finance.read or finance.ap_po.read.
- Opens: `/finance/receivables`
- Plan shown to the user: (1) Read the open invoices. (2) Group balances by days overdue. (3) List the largest overdue balances.
- Arguments: `type` (optional): AR (receivables) or AP (payables)
- Example requests: "Show the receivables ageing"; "Who owes us money and for how long?"; "Payables ageing report"

### `finance.budget_vs_actual`: Budget against actual

Compares actual spend (posted supplier invoices plus approved expenses) with the quarterly budget per department and budget line.

- Module: finance. Risk tier: **read**. Permission: finance.read or finance.dept.read.
- Opens: `/finance/budgets`
- Plan shown to the user: (1) Identify the finance module. (2) Read the budget lines of the quarter. (3) Sum posted supplier invoices and approved expenses. (4) Compute the variance per department. (5) Verify the budget total with a second query.
- Arguments: `period` (optional): A quarter: this_quarter (default), last_quarter or YYYY-Qn; `department_id` (optional)
- Example requests: "Compare actual expenditure with our quarterly budget."; "Are we over budget this quarter?"; "Budget vs actual for Engineering last quarter"

### `finance.create_invoice`: Create an invoice

Creates a draft customer (AR) or supplier (AP) invoice.

- Module: finance. Risk tier: **medium**. Permission: finance.manage.
- Opens: `/finance/invoices`
- Plan shown to the user: (1) Identify the finance module. (2) Resolve the customer or supplier. (3) Compute VAT and the total. (4) Show the invoice for confirmation. (5) Create the draft and re-read it.
- Arguments: `type`: AR (to a customer) or AP (from a supplier); `counterparty`: Customer or supplier name; `amount`: Net amount in EUR; `description` (optional); `number` (optional): Supplier's invoice number (AP); `issue_date` (optional); `due_date` (optional); `category` (optional); `document_id` (optional)
- Example requests: "Create an invoice for Solara Hotels for EUR 12,000"; "Add a supplier invoice from Orbis Packaging, EUR 3,400"

### `finance.department_spending`: Spending by department

Operating spend per department and category for a period, with the previous period.

- Module: finance. Risk tier: **read**. Permission: finance.read or finance.dept.read.
- Opens: `/finance`
- Plan shown to the user: (1) Sum posted supplier invoices and approved expenses per department. (2) Compare with the previous period.
- Arguments: `period` (optional): this_month, last_month, this_quarter (default), last_quarter, ytd, last_12_months, YYYY-MM or YYYY-Qn
- Example requests: "Show spending by department this quarter"; "Which department spent the most last month?"; "Department-wise expenditure"

### `finance.financial_report`: Financial report for management

Management report computed from live records: profit and loss with variance, budget against actual, receivables and payables ageing. Downloadable as Markdown and Excel.

- Module: finance. Risk tier: **low**. Permission: finance.read.
- Opens: `/finance/reports`
- Plan shown to the user: (1) Identify the finance module. (2) Compute profit and loss and the change on the previous period. (3) Compare actual spend with the budget. (4) Age receivables and payables. (5) Assemble the report and record that it was generated.
- Arguments: `period` (optional): this_month, last_month, this_quarter (default), last_quarter, ytd, last_12_months, YYYY-MM or YYYY-Qn
- Example requests: "Prepare a financial report for management."; "Generate the monthly financial report"; "I need a P&L summary for Q3"

### `finance.list_expenses`: List expenses

Expenses the caller may see (own, own department, or all for finance).

- Module: finance. Risk tier: **read**. Permission: expenses.submit or finance.dept.read or finance.read.
- Opens: `/finance/expenses`
- Plan shown to the user: (1) Read the expenses within your scope. (2) Total the amounts.
- Arguments: `status` (optional): submitted, approved, rejected or reimbursed; `period` (optional); `mine` (optional): Only the caller's own expenses; `department_id` (optional); `category` (optional)
- Example requests: "Show my expenses"; "List expenses waiting for approval"; "Travel expenses this quarter"

### `finance.list_invoices`: List invoices

Invoices filtered by type, status, period and counterparty. For unpaid invoices the period is the month or quarter they fall due in.

- Module: finance. Risk tier: **read**. Permission: finance.read or finance.ap_po.read.
- Opens: `/finance/invoices`
- Plan shown to the user: (1) Identify the finance module. (2) Filter invoices by status, type and period. (3) Total the open balances. (4) Verify the count and total with a second query.
- Arguments: `type` (optional): AR = receivable (customers), AP = payable (suppliers); `status` (optional): outstanding (unpaid), overdue, paid, draft, sent or void; `period` (optional): Period key, e.g. this_month, last_quarter, 2026-10; `customer_id` (optional); `supplier_id` (optional)
- Example requests: "Show me the outstanding invoices for this month."; "Which supplier invoices are overdue?"; "List unpaid invoices from Alpine Retail Group"

### `finance.overview`: Revenue, expenses and profit

Revenue, expenses, net profit and margin for a period from the ledger, with the previous period.

- Module: finance. Risk tier: **read**. Permission: finance.read.
- Opens: `/finance`
- Plan shown to the user: (1) Read the ledger for the period. (2) Sum revenue and expense accounts. (3) Compare with the previous period.
- Arguments: `period` (optional): this_month, last_month, this_quarter (default), last_quarter, ytd, last_12_months, YYYY-MM or YYYY-Qn
- Example requests: "What was our revenue last month?"; "How profitable were we this quarter?"; "Show income and expenses year to date"

### `finance.record_expense`: Record an expense

Records an own expense and submits it. Up to the policy limit it is approved automatically; above it the approval chain decides.

- Module: finance. Risk tier: **medium**. Permission: expenses.submit.
- Opens: `/finance/expenses`
- Plan shown to the user: (1) Identify the finance module. (2) Check the expense policy for the amount. (3) Show the expense for confirmation. (4) Record and submit it. (5) Re-read the record to verify.
- Arguments: `amount`: Amount in EUR; `description`: What the expense was for; `category` (optional): One of: cloud, components, facilities, hardware, logistics, marketing, meals, office, other, professional_services, recruitment, software, training, travel; `date` (optional): Date of the expense (default today)
- Example requests: "Record an expense of EUR 84 for a client lunch"; "Log a EUR 640 train ticket to Munich"; "Submit my hotel receipt, 210 euros"

### `finance.record_payment`: Record a payment

Records a payment against an invoice (internal record only: no bank transfer). A supplier payment goes to the approval chain first.

- Module: finance. Risk tier: **high**. Permission: finance.manage.
- Opens: `/finance/invoices`
- Plan shown to the user: (1) Find the invoice and its open balance. (2) Check the payment approval policy. (3) Show the payment for confirmation. (4) Record it, or submit it for approval if it is a supplier payment. (5) Re-read the invoice to verify.
- Arguments: `number`: Invoice number; `amount` (optional): Defaults to the open balance
- Example requests: "Record a payment for INV-2026-0142"; "Mark BILL-2026-0007 as paid"; "Pay invoice MER-51234"

### `finance.set_budget`: Create or change a budget

Proposes a budget line for a department, category and quarter. High risk: it is applied only after the approval chain approves it.

- Module: finance. Risk tier: **high**. Permission: finance.manage.
- Opens: `/finance/budgets`
- Plan shown to the user: (1) Identify the finance module. (2) Read the current budget line. (3) Check the budget approval policy. (4) Show the change for confirmation. (5) Submit it for approval. (6) Record the operation.
- Arguments: `department_id`: Department id; `category`: One of: cloud, components, facilities, hardware, logistics, marketing, meals, office, other, professional_services, recruitment, software, training, travel; `amount`: New budget in EUR; `period` (optional): A quarter: this_quarter (default), YYYY-Qn
- Example requests: "Increase the Sales marketing budget to EUR 40,000 this quarter"; "Set the HR training budget for Q1 2027 to 12,000 euros"

### `finance.trial_balance`: General ledger overview

Movement and balance per ledger account for a period.

- Module: finance. Risk tier: **read**. Permission: finance.read.
- Opens: `/finance/ledger`
- Plan shown to the user: (1) Read the ledger. (2) Total debits and credits per account.
- Arguments: `period` (optional): this_month, last_month, this_quarter (default), last_quarter, ytd, last_12_months, YYYY-MM or YYYY-Qn
- Example requests: "Show the general ledger overview"; "Trial balance for last month"; "Chart of accounts balances"

### `finance.update_invoice_status`: Post or void an invoice

Posts a draft invoice to the ledger, or voids an unpaid invoice.

- Module: finance. Risk tier: **medium**. Permission: finance.manage.
- Opens: `/finance/invoices`
- Plan shown to the user: (1) Find the invoice. (2) Check that its status allows the change. (3) Show the change for confirmation. (4) Apply it and re-read the invoice.
- Arguments: `number`: Invoice number, e.g. INV-2026-0142; `action`: send (post a draft) or void
- Example requests: "Send invoice INV-2026-0150"; "Void invoice INV-2026-0003"

### `hr.attendance_report`: Attendance report

Attendance summary per department and employee for a period (default: this month), within the caller's scope.

- Module: hr. Risk tier: **low**. Permission: hr.self or hr.records.read.
- Opens: `/hr/attendance`
- Plan shown to the user: (1) Identify the HR module. (2) Read attendance records for the period, within your scope. (3) Summarise days present, remote, on leave, sick and absent. (4) Compute attendance rates.
- Arguments: `period` (optional): Default this_month; `department_id` (optional)
- Example requests: "Prepare the monthly attendance report."; "Attendance for Engineering last month"; "How was attendance this month?"

### `hr.employee_lookup`: Employee profile

An employee's profile. Salary, personal data and leave data appear only if the caller is permitted to see them; otherwise they are listed as restricted.

- Module: hr. Risk tier: **read**. Permission: directory.read.
- Opens: `/hr`
- Plan shown to the user: (1) Find the employee in the directory. (2) Check which field groups you may see. (3) Return the permitted fields.
- Arguments: `employee_id`: Employee id or email
- Example requests: "Who is Stefan Novak?"; "Show Emma Lindqvist's profile"; "What is Tom Becker's salary?"

### `hr.headcount`: Headcount

Active employees by department and location, and joiners and leavers per quarter.

- Module: hr. Risk tier: **read**. Permission: directory.read.
- Opens: `/hr`
- Plan shown to the user: (1) Count active employees by department and location. (2) Count joiners and leavers per quarter.
- Example requests: "How many employees do we have?"; "Headcount by department"; "What is our team size?"

### `hr.leave_balance`: Leave balance

The caller's annual leave entitlement, days used, pending and remaining.

- Module: hr. Risk tier: **read**. Permission: hr.self.
- Opens: `/hr/leave`
- Plan shown to the user: (1) Read your leave entitlement and approved leave this year.
- Example requests: "How many leave days do I have left?"; "What is my holiday balance?"; "My remaining vacation"

### `hr.list_employees`: Employee directory

The employee directory (name, title, department, location), optionally for one department.

- Module: hr. Risk tier: **read**. Permission: directory.read.
- Opens: `/hr`
- Plan shown to the user: (1) Read the employee directory with the filters.
- Arguments: `department_id` (optional); `q` (optional): Search in name, title or email; `location` (optional)
- Example requests: "List employees in Sales"; "Show the engineering team"; "Show everyone in Finance"

### `hr.list_leave`: Leave requests

Leave requests by status, within the caller's scope.

- Module: hr. Risk tier: **read**. Permission: hr.self or hr.records.read.
- Opens: `/hr/leave`
- Plan shown to the user: (1) Read leave requests with the status, within your scope.
- Arguments: `status` (optional): pending, approved, rejected or cancelled; `department_id` (optional); `mine` (optional)
- Example requests: "Show pending leave requests"; "Which leave requests are waiting for approval?"; "My leave requests"

### `hr.my_payslips`: My payslips

The caller's own payslips (simulated administrative records).

- Module: hr. Risk tier: **read**. Permission: hr.self.
- Opens: `/hr/payroll`
- Plan shown to the user: (1) Read your own payslips.
- Example requests: "Show my payslips"; "My last payslip"; "What was my net pay last month?"

### `hr.new_joiners`: New joiners

Employees who joined in a period, by department, with the previous period for comparison.

- Module: hr. Risk tier: **read**. Permission: directory.read.
- Opens: `/hr`
- Plan shown to the user: (1) Identify the HR module. (2) Count employees by hire date in the period. (3) Verify the count with a second query.
- Arguments: `period` (optional): Default this_quarter
- Example requests: "How many employees joined this quarter?"; "Who started last month?"; "New hires this year"

### `hr.on_leave`: Who is on leave

People whose approved leave covers a day (today by default), within what the caller may see: everyone for HR, the own department for managers, only oneself otherwise.

- Module: hr. Risk tier: **read**. Permission: hr.self or hr.records.read.
- Opens: `/hr/leave`
- Plan shown to the user: (1) Identify the HR module. (2) Read approved leave that covers the day, within your scope. (3) Verify the count with a second query.
- Arguments: `date` (optional): Day to check (default today)
- Example requests: "Show me employees currently on leave."; "Who is off today?"; "Who's on holiday this Friday?"

### `hr.onboarding_status`: Onboarding status

Onboarding checklists of recent joiners, within the caller's scope.

- Module: hr. Risk tier: **read**. Permission: hr.self or hr.records.read.
- Opens: `/hr/onboarding`
- Plan shown to the user: (1) Read onboarding tasks of recent joiners within your scope. (2) Compute progress per person.
- Example requests: "How is onboarding going?"; "Show onboarding progress for new joiners"; "Which onboarding tasks are overdue?"

### `hr.payroll_summary`: Payroll summary

Payroll totals by month and department. Payroll is a simulated administrative module: the runs are records only and nothing is paid.

- Module: hr. Risk tier: **read**. Permission: payroll.read.
- Opens: `/hr/payroll`
- Plan shown to the user: (1) Check that you may see payroll totals. (2) Sum the payroll runs in the period. (3) Break the cost down by department.
- Arguments: `period` (optional): Default this_quarter
- Example requests: "Show the payroll summary"; "What did payroll cost last quarter?"; "Payroll by department"

### `hr.recruitment_pipeline`: Recruitment pipeline

Open positions and candidates by stage (own department's openings for managers).

- Module: hr. Risk tier: **read**. Permission: hr.records.read or hr.team.read.
- Opens: `/hr/recruitment`
- Plan shown to the user: (1) Read the job openings within your scope. (2) Count candidates per stage.
- Example requests: "Show the recruitment pipeline"; "How many open positions do we have?"; "Where are we with hiring?"

### `hr.request_leave`: Request leave

Requests leave for the caller. The request goes to the department manager for approval.

- Module: hr. Risk tier: **low**. Permission: hr.self.
- Opens: `/hr/leave`
- Plan shown to the user: (1) Identify the HR module. (2) Check the dates and your leave balance. (3) Create the leave request. (4) Submit it to your department manager. (5) Re-read the request to verify.
- Arguments: `start_date`: First day of leave (YYYY-MM-DD); `end_date` (optional): Last day of leave (default: the start date); `leave_type` (optional): annual, sick, parental, unpaid or other; `reason` (optional)
- Example requests: "Request leave from 3 March to 7 March"; "I need next Friday off"; "Book annual leave 12-16 January"

### `integrations.import_file`: Import an attached file

Imports an uploaded CSV or Excel file: detects the record type from the headers, proposes a column mapping, validates every row, and imports on confirmation. Undoable as a batch.

- Module: integrations. Risk tier: **medium**. Permission: imports.finance or imports.hr or imports.procurement.
- Opens: `/integrations`
- Plan shown to the user: (1) Read the headers of the attached file. (2) Detect the record type and map the columns. (3) Validate every row. (4) Show the mapping and validation result for confirmation. (5) Import the valid rows in one transaction. (6) Record the import batch so it can be undone.
- Arguments: `batch_id`: Staged upload to import; `record_type` (optional): invoices, expenses, employees, suppliers, customers, purchase_orders or budgets; `mapping` (optional): Target field -> source column
- Example requests: "Import the attached file"; "Load this spreadsheet of supplier invoices"; "Import these expenses from the CSV"

### `integrations.status`: Integration status

Which integrations are connected (a real check succeeded), simulated (demo fixture data) or not connected, with the last synchronisation.

- Module: integrations. Risk tier: **read**. Permission: integrations.view.
- Opens: `/integrations`
- Plan shown to the user: (1) Read the state of every connector. (2) Separate connected from simulated.
- Example requests: "Which integrations are connected?"; "Is Salesforce connected?"; "Integration status"

### `knowledge.ask`: Ask the knowledge layer (CompanyBrain)

Asks the connected knowledge layer (CompanyBrain) a question about policies, decisions and documents on behalf of the caller, and shows its answer with citations. Says so plainly when CompanyBrain is not connected.

- Module: knowledge. Risk tier: **read**. Permission: knowledge.ask.
- Opens: `/integrations`
- Plan shown to the user: (1) Check whether the knowledge layer is connected. (2) Ask it on your behalf. (3) Show its answer with the sources it cites.
- Arguments: `question`: The question for the company knowledge layer
- Example requests: "What is our remote working policy?"; "Why did we choose Helvetia over Baltic?"; "Who decided the cloud migration approach?"

### `operations.bottlenecks`: Operational bottlenecks

Where work is stuck: blocked tasks, overdue deliveries by supplier, slow approvals, stale projects, overdue task clusters and over-allocated people.

- Module: operations. Risk tier: **read**. Permission: operations.read.
- Opens: `/operations`
- Plan shown to the user: (1) Identify the operations module. (2) Group blocked tasks by what blocks them. (3) Find overdue deliveries, slow approvals and stale projects. (4) Rank the findings by severity.
- Example requests: "Identify operational bottlenecks."; "What is holding work up?"; "Where are we stuck?"

### `operations.delayed_projects`: Delayed projects

Projects whose forecast or current date is past the planned deadline, and projects with no update for 45 days or more.

- Module: operations. Risk tier: **read**. Permission: projects.read.
- Opens: `/projects`
- Plan shown to the user: (1) Identify the operations module. (2) Compare each project's forecast with its deadline. (3) Flag projects without a recent update. (4) Verify the count with a second query.
- Example requests: "Which projects are delayed?"; "Are any projects behind schedule?"; "Show projects at risk"

### `operations.kpis`: Operational KPIs

On-time delivery rate, overdue tasks, approval cycle time and project health, each with the counts behind it.

- Module: operations. Risk tier: **read**. Permission: operations.read.
- Opens: `/operations`
- Plan shown to the user: (1) Compute the on-time delivery rate from deliveries. (2) Count overdue and blocked tasks. (3) Measure the approval cycle time. (4) Summarise project health.
- Example requests: "Show the operational KPIs"; "What is our on-time delivery rate?"; "Operations metrics"

### `operations.weekly_report`: Weekly operational report

The last seven days of operations: tasks, deliveries, approvals, project changes and bottlenecks. Downloadable as Markdown and Excel.

- Module: operations. Risk tier: **low**. Permission: operations.read.
- Opens: `/operations`
- Plan shown to the user: (1) Identify the operations module. (2) Count tasks completed, due and overdue in the last seven days. (3) Count deliveries received and late. (4) Count approvals submitted and decided. (5) List delayed projects and bottlenecks. (6) Assemble the report and record that it was generated.
- Example requests: "Prepare a weekly operational report."; "Weekly ops summary"; "What happened in operations this week?"

### `platform.attention`: What needs my attention

A personal list computed from records: approvals to decide, own pending requests, own overdue tasks, and role-specific queues.

- Module: platform. Risk tier: **read**. Permission: agent.use.
- Opens: `/`
- Plan shown to the user: (1) Count requests waiting for your decision. (2) Count your own open requests and tasks. (3) Add the queues of your role.
- Example requests: "What needs my attention?"; "What should I look at today?"; "Anything urgent?"

### `platform.capabilities`: What the agent can do

Lists the capabilities available to the caller's role, with example requests.

- Module: platform. Risk tier: **read**. Permission: agent.use.
- Opens: `/agent`
- Plan shown to the user: (1) List the tools your role may use.
- Example requests: "What can you do?"; "Help"; "How can you help me?"

### `procurement.compare_quotations`: Compare supplier quotations

Compares quotations on price, delivery time, quality rating, payment terms and supplier reliability with a weighted score, and recommends one with the reasons.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/quotations`
- Plan shown to the user: (1) Identify the procurement module. (2) Find the latest quotations for the item. (3) Score price, delivery time, quality, payment terms and reliability. (4) Rank the suppliers and state the reasons.
- Arguments: `item_id` (optional): Catalogue item; default: the item of the latest quotation; `latest` (optional): How many of the most recent quotations to compare; `quotation_ids` (optional)
- Example requests: "Compare our three latest supplier quotations."; "Which monitor quotation is best?"; "Compare the laptop quotes"

### `procurement.create_purchase_order`: Create a purchase order

Prepares a purchase order from the best valid quotation for an item, from a named quotation, or from an approved requisition, and submits it for approval. It is never issued before approval.

- Module: procurement. Risk tier: **high**. Permission: procurement.manage or procurement.po.prepare.
- Opens: `/procurement/purchase-orders`
- Plan shown to the user: (1) Identify the procurement department. (2) Find approved suppliers. (3) Retrieve the selected quotation. (4) Calculate purchase value. (5) Check the user's approval authority. (6) Prepare the purchase order. (7) Request approval if required. (8) Execute the authorized action. (9) Record the operation.
- Arguments: `item_id` (optional): Catalogue item to order; `quantity` (optional): How many; `quotation_id` (optional): Quotation to order from (id or number); `requisition_id` (optional): Approved requisition to order (id or number); `supplier_id` (optional): Supplier, when no quotation is used; `unit_price` (optional); `department_id` (optional)
- Example requests: "Create a purchase order for 10 laptops."; "Draft a PO from quotation QUO-2026-0037"; "Order the approved requisition PR-2026-0038 from Vertex IT"

### `procurement.create_requisition`: Create a purchase requisition

Creates a draft purchase requisition for a catalogue item for the caller. A draft orders nothing; submitting it is a separate step.

- Module: procurement. Risk tier: **low**. Permission: procurement.requisition.
- Opens: `/procurement/requisitions`
- Plan shown to the user: (1) Identify the procurement module. (2) Find the catalogue item and its price. (3) Calculate the estimated value. (4) Check which approval the requisition will need. (5) Create the draft requisition. (6) Re-read the record to verify. (7) Record the operation.
- Arguments: `item_id`: Catalogue item to request; `quantity`: How many; `justification` (optional)
- Example requests: "Create a purchase requisition for 20 monitors."; "I need 3 office chairs"; "Raise a requisition for 5 laptops for the new joiners"

### `procurement.issue_purchase_order`: Issue a purchase order

Records an approved purchase order as issued. EnterpriseOS does not claim a transmission to the supplier unless a connector confirmed it.

- Module: procurement. Risk tier: **high**. Permission: procurement.manage.
- Opens: `/procurement/purchase-orders`
- Plan shown to the user: (1) Find the purchase order. (2) Check that its approval request is fully approved. (3) Show it for confirmation. (4) Record the issue. (5) Report whether any connector transmitted it.
- Arguments: `number`: Purchase order number, e.g. PO-2026-0071
- Example requests: "Issue PO-2026-0070 to the supplier"; "Release purchase order PO-2026-0069"

### `procurement.list_purchase_orders`: List purchase orders

Purchase orders by status. 'pending' means not yet completed: awaiting approval, approved, issued or partially received.

- Module: procurement. Risk tier: **read**. Permission: procurement.read or procurement.dept.read.
- Opens: `/procurement/purchase-orders`
- Plan shown to the user: (1) Identify the procurement module. (2) Filter purchase orders by status. (3) Total their net value. (4) Verify the count and value with a second query.
- Arguments: `status` (optional): pending (= not yet completed), draft, pending_approval, approved, issued, partially_received, received, rejected, cancelled; `supplier_id` (optional); `period` (optional)
- Example requests: "Show all pending purchase orders."; "Which purchase orders are awaiting approval?"; "List open POs for Vertex IT"

### `procurement.list_quotations`: List quotations

Quotations by supplier or item.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/quotations`
- Plan shown to the user: (1) Read the quotations with the filters.
- Arguments: `supplier_id` (optional); `item_id` (optional); `valid_only` (optional)
- Example requests: "Show quotations from Vertex IT"; "List valid quotations"; "What quotes do we have for laptops?"

### `procurement.list_requisitions`: List purchase requisitions

Purchase requisitions the caller may see (own, own department, or all for procurement).

- Module: procurement. Risk tier: **read**. Permission: procurement.requisition or procurement.read.
- Opens: `/procurement/requisitions`
- Plan shown to the user: (1) Read requisitions within your scope.
- Arguments: `status` (optional): draft, pending_approval, approved, rejected, converted, cancelled; `mine` (optional)
- Example requests: "Show my requisitions"; "Which purchase requests are waiting for approval?"; "List approved requisitions"

### `procurement.list_suppliers`: Supplier directory

The supplier directory.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/suppliers`
- Plan shown to the user: (1) Read the supplier directory.
- Arguments: `category` (optional); `q` (optional)
- Example requests: "List our suppliers"; "Show hardware suppliers"; "Which vendors do we use for logistics?"

### `procurement.overdue_deliveries`: Overdue deliveries

Deliveries that have missed their expected date and have not arrived.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/deliveries`
- Plan shown to the user: (1) Read deliveries that are past their expected date and not delivered. (2) Group them by supplier.
- Arguments: `supplier_id` (optional)
- Example requests: "Which deliveries are overdue?"; "Late deliveries from Meridian"; "Show delayed shipments"

### `procurement.spend_analysis`: Procurement spend

Committed procurement spend (approved, issued and received purchase orders) by category, supplier and month, against the like-for-like previous period.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement`
- Plan shown to the user: (1) Sum the net value of approved, issued and received purchase orders. (2) Compare with the same span of the previous period. (3) Break it down by category and supplier.
- Arguments: `period` (optional): Default this_quarter
- Example requests: "How much did procurement spend this quarter?"; "Procurement spending by supplier"; "Has procurement expenditure gone up?"

### `procurement.submit_requisition`: Submit a requisition

Submits an own draft requisition. The policy approves small ones automatically; the others go to the department manager.

- Module: procurement. Risk tier: **medium**. Permission: procurement.requisition.
- Opens: `/procurement/requisitions`
- Plan shown to the user: (1) Find the requisition. (2) Check the approval policy for its value. (3) Show it for confirmation. (4) Submit it. (5) Re-read the record to verify.
- Arguments: `number`: Requisition number, e.g. PR-2026-0044
- Example requests: "Submit PR-2026-0044 for approval"; "Send my requisition PR-2026-0045 for approval"

### `procurement.supplier_performance`: Supplier performance ranking

Suppliers ranked by on-time delivery rate, from the weakest.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/suppliers`
- Plan shown to the user: (1) Compute on-time delivery rates from deliveries. (2) Rank suppliers from the weakest.
- Example requests: "Which suppliers are least reliable?"; "Rank suppliers by delivery performance"; "Supplier scorecard"

### `procurement.supplier_profile`: Supplier profile and performance

A supplier's profile: delivery performance, open orders, spend and (where permitted) open invoices.

- Module: procurement. Risk tier: **read**. Permission: procurement.read.
- Opens: `/procurement/suppliers`
- Plan shown to the user: (1) Find the supplier. (2) Compute delivery performance from deliveries. (3) Read open orders and, if permitted, open invoices.
- Arguments: `supplier_id`: Supplier id or name
- Example requests: "How is Meridian Logistics performing?"; "Tell me about Helvetia Components"; "Supplier profile for Vertex IT"

### `projects.create_task`: Create a task

Creates a task assigned to the caller, optionally in a project.

- Module: projects. Risk tier: **low**. Permission: projects.read.
- Opens: `/projects`
- Plan shown to the user: (1) Identify the project, if one is named. (2) Create the task assigned to you. (3) Re-read the record to verify.
- Arguments: `title`: What has to be done; `project_id` (optional); `due_date` (optional); `priority` (optional)
- Example requests: "Create a task to review the vendor shortlist by Friday"; "Add a task: update the API documentation"; "Remind me to call Meridian tomorrow"

### `projects.resource_allocation`: Resource allocation

Who is allocated to which project and who is allocated above 100%.

- Module: projects. Risk tier: **read**. Permission: projects.read.
- Opens: `/projects`
- Plan shown to the user: (1) Read allocations of active projects. (2) Sum each person's allocation. (3) Flag totals above 100%.
- Example requests: "Who is over-allocated?"; "Show resource allocation"; "Is anyone overbooked?"

### `projects.status`: Project status

Status of one project (progress, health, deadline, open and blocked tasks) or the list of all projects. Budget and cost only for callers allowed to see them.

- Module: projects. Risk tier: **read**. Permission: projects.read.
- Opens: `/projects`
- Plan shown to the user: (1) Read the project and its tasks. (2) Compute progress and health.
- Arguments: `project_id` (optional): Project id, code or name; omit for all projects
- Example requests: "How is Project Alpha doing?"; "Status of the Cloud Migration"; "Show all active projects"

### `projects.tasks_due`: Tasks

Open tasks: the caller's own by default, or all tasks of a project for managers.

- Module: projects. Risk tier: **read**. Permission: projects.read.
- Opens: `/projects`
- Plan shown to the user: (1) Read open tasks within your scope. (2) Order them by due date.
- Arguments: `mine` (optional): Only tasks assigned to the caller; `overdue` (optional); `due_within_days` (optional): Tasks due within this many days; `project_id` (optional)
- Example requests: "What are my tasks?"; "Show my overdue tasks"; "Tasks due this week"

### `sales.customer_summary`: Customer summary

A customer's revenue, open deals and receivables, or the customer list ranked by revenue.

- Module: sales. Risk tier: **read**. Permission: sales.read or sales.manage.
- Opens: `/sales/customers`
- Plan shown to the user: (1) Find the customer. (2) Sum revenue and open invoices. (3) List the open deals.
- Arguments: `customer_id` (optional): Customer id or name; omit for the customer list
- Example requests: "Tell me about Alpine Retail Group"; "Who are our biggest customers?"; "How much does Solara Hotels owe us?"

### `sales.pipeline`: Sales pipeline

Deals by stage, open and weighted value, win rate and the forecast by expected close month.

- Module: sales. Risk tier: **read**. Permission: sales.read or sales.manage.
- Opens: `/sales`
- Plan shown to the user: (1) Read the deals by stage. (2) Compute the weighted value and the win rate. (3) Build the forecast by close month.
- Example requests: "Show the sales pipeline"; "What does the forecast look like?"; "How many open deals do we have?"

### `workflows.run`: Run a workflow

Runs a workflow now, optionally on a record, as the caller. Steps call the same services, so permissions and approvals apply.

- Module: workflows. Risk tier: **medium**. Permission: workflows.manage or workflows.run.finance or workflows.run.hr or workflows.run.procurement.
- Opens: `/workflows`
- Plan shown to the user: (1) Find the workflow. (2) Check that you may run workflows of its category. (3) Show its steps for confirmation. (4) Run it step by step. (5) Report each step and any failure.
- Arguments: `workflow`: Workflow id or name; `record` (optional): Record number to run it on (e.g. an invoice or supplier)
- Example requests: "Run the supplier evaluation workflow for Meridian Logistics"; "Start the monthly financial reporting workflow"; "Run invoice processing on BILL-2026-0003"

### `workflows.status`: Workflows and recent runs

The workflows, whether they are active, and their recent runs including failures.

- Module: workflows. Risk tier: **read**. Permission: workflows.view.
- Opens: `/workflows`
- Plan shown to the user: (1) Read the workflows. (2) Read the latest runs and their errors.
- Example requests: "Show the workflows"; "Did any workflow fail?"; "Workflow run history"

## How requests are recognised, and how that is measured

The recogniser first decides what kind of request it has: a question or a request to be shown something, an instruction to change something, or an instruction it has no tool for. A question is never routed to a tool that changes records, and an instruction is never answered with an unrelated list. It then scores the rules; each required concept must rest on different words of the request. The confidence is lowered when a second tool fits almost as well, when the match rests on vague words only, when a one-word rule leaves much of the request unexplained, when the verb of an instruction was not understood, or when the request asks to change many records at once. Below the threshold the agent declines and lists the closest capabilities.

`evals/router_dev.jsonl` holds 197 labelled phrasings. Latest run (`enterpriseos eval router`): 189 of 189 requests routed to the right tool, 0 to a wrong tool, 8 of 8 out-of-scope requests declined. This is a development set: the rules were tuned with these phrasings in view, so it shows coverage, not generalisation. Results on independent sets, with wrong-tool and declined counts reported separately, are in `evals/results/` and summarised in the README.
