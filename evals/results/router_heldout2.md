# Router independent (held-out) set

Set: `evals/router_heldout2.jsonl` (80 phrasings; 60 of 65 tools have at least one phrasing).

Engine: deterministic rules (no language model). Confidence threshold: 0.6.

**Independent set: written without access to the rules and not used to change them before this run.**

| Measure | Result |
| --- | --- |
| Overall accuracy | 70 / 80 (87.5%) |
| Requests that name a capability, routed to the right tool | 62 / 72 (86.1%) |
| ... routed to a **wrong tool** | 2 / 72 (2.8%) |
| ... **declined** although a tool exists | 8 / 72 (11.1%) |
| Out-of-scope requests declined | 8 / 8 (100.0%) |
| Out-of-scope requests acted on | 0 / 8 (0.0%) |

## Misses

| Request | Expected | Outcome | Predicted | Best guess (confidence) |
| --- | --- | --- | --- | --- |
| How does our actual spend compare with the plan for this quarter? | finance.budget_vs_actual | declined | declined | none |
| Which time-off requests are still pending? | hr.list_leave | declined | declined | none |
| Which supplier quote should we accept for the laptops? | procurement.compare_quotations | wrong tool | procurement.list_quotations | procurement.list_quotations (0.72) |
| Which POs haven't been approved yet? | procurement.list_purchase_orders | declined | declined | none |
| Show the supplier directory. | procurement.list_suppliers | wrong tool | hr.list_employees | hr.list_employees (0.79) |
| Open the profile for Nordlicht Cloud. | procurement.supplier_profile | declined | declined | none |
| How has Helvetia Components performed on quality and delivery? | procurement.supplier_performance | declined | declined | none |
| What does the expense policy say about hotel costs? | knowledge.ask | declined | declined | knowledge.ask (0.55) |
| What did management decide about the cloud migration? | knowledge.ask | declined | declined | projects.status (0.45) |
| What kinds of things can I ask you? | platform.capabilities | declined | declined | none |

## Per tool

| Tool | Phrasings | Correct |
| --- | --- | --- |
| `approvals.decide` | 2 | 2 |
| `approvals.my_queue` | 1 | 1 |
| `approvals.request_status` | 1 | 1 |
| `cross.department_scorecards` | 1 | 1 |
| `cross.headcount_vs_revenue` | 1 | 1 |
| `cross.recruitment_vs_budget` | 1 | 1 |
| `cross.supplier_risk` | 1 | 1 |
| `documents.search` | 1 | 1 |
| `finance.ageing` | 1 | 1 |
| `finance.budget_vs_actual` | 2 | 1 |
| `finance.create_invoice` | 1 | 1 |
| `finance.department_spending` | 1 | 1 |
| `finance.financial_report` | 1 | 1 |
| `finance.list_expenses` | 1 | 1 |
| `finance.list_invoices` | 2 | 2 |
| `finance.overview` | 1 | 1 |
| `finance.record_expense` | 1 | 1 |
| `finance.record_payment` | 1 | 1 |
| `finance.set_budget` | 1 | 1 |
| `finance.trial_balance` | 1 | 1 |
| `hr.attendance_report` | 1 | 1 |
| `hr.employee_lookup` | 2 | 2 |
| `hr.headcount` | 1 | 1 |
| `hr.leave_balance` | 1 | 1 |
| `hr.list_employees` | 1 | 1 |
| `hr.list_leave` | 1 | 0 |
| `hr.my_payslips` | 1 | 1 |
| `hr.new_joiners` | 1 | 1 |
| `hr.on_leave` | 2 | 2 |
| `hr.onboarding_status` | 1 | 1 |
| `hr.payroll_summary` | 1 | 1 |
| `hr.recruitment_pipeline` | 1 | 1 |
| `hr.request_leave` | 1 | 1 |
| `integrations.status` | 2 | 2 |
| `knowledge.ask` | 2 | 0 |
| `operations.bottlenecks` | 1 | 1 |
| `operations.delayed_projects` | 1 | 1 |
| `operations.kpis` | 1 | 1 |
| `operations.weekly_report` | 1 | 1 |
| `platform.attention` | 1 | 1 |
| `platform.capabilities` | 1 | 0 |
| `procurement.compare_quotations` | 2 | 1 |
| `procurement.create_purchase_order` | 2 | 2 |
| `procurement.create_requisition` | 2 | 2 |
| `procurement.list_purchase_orders` | 2 | 1 |
| `procurement.list_quotations` | 1 | 1 |
| `procurement.list_requisitions` | 1 | 1 |
| `procurement.list_suppliers` | 1 | 0 |
| `procurement.overdue_deliveries` | 1 | 1 |
| `procurement.spend_analysis` | 1 | 1 |
| `procurement.supplier_performance` | 1 | 0 |
| `procurement.supplier_profile` | 1 | 0 |
| `projects.create_task` | 1 | 1 |
| `projects.resource_allocation` | 1 | 1 |
| `projects.status` | 2 | 2 |
| `projects.tasks_due` | 1 | 1 |
| `sales.customer_summary` | 1 | 1 |
| `sales.pipeline` | 1 | 1 |
| `workflows.run` | 1 | 1 |
| `workflows.status` | 1 | 1 |
