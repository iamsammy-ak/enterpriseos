# Router development set

Set: `evals/router_dev2.jsonl` (78 phrasings; 62 of 65 tools have at least one phrasing).

Engine: deterministic rules (no language model). Confidence threshold: 0.6.

**Development set: the rules were tuned with these phrasings in view. It is not a held-out test.**

| Measure | Result |
| --- | --- |
| Overall accuracy | 75 / 78 (96.2%) |
| Requests that name a capability, routed to the right tool | 65 / 68 (95.6%) |
| ... routed to a **wrong tool** | 0 / 68 (0.0%) |
| ... **declined** although a tool exists | 3 / 68 (4.4%) |
| Out-of-scope requests declined | 10 / 10 (100.0%) |
| Out-of-scope requests acted on | 0 / 10 (0.0%) |

## Misses

| Request | Expected | Outcome | Predicted | Best guess (confidence) |
| --- | --- | --- | --- | --- |
| Which customers are behind on their payments? | finance.list_invoices | declined | declined | sales.customer_summary (0.52) |
| What were sales and costs in Q3? | finance.overview | declined | declined | none |
| Where does the Alpine Retail Rollout stand? | projects.status | declined | declined | projects.status (0.46) |

## Per tool

| Tool | Phrasings | Correct |
| --- | --- | --- |
| `approvals.decide` | 1 | 1 |
| `approvals.my_queue` | 1 | 1 |
| `approvals.request_status` | 1 | 1 |
| `cross.department_scorecards` | 1 | 1 |
| `cross.headcount_vs_revenue` | 1 | 1 |
| `cross.recruitment_vs_budget` | 1 | 1 |
| `cross.supplier_risk` | 1 | 1 |
| `documents.search` | 1 | 1 |
| `finance.ageing` | 1 | 1 |
| `finance.budget_vs_actual` | 2 | 2 |
| `finance.create_invoice` | 1 | 1 |
| `finance.department_spending` | 1 | 1 |
| `finance.financial_report` | 1 | 1 |
| `finance.list_expenses` | 1 | 1 |
| `finance.list_invoices` | 2 | 1 |
| `finance.overview` | 2 | 1 |
| `finance.record_expense` | 1 | 1 |
| `finance.record_payment` | 1 | 1 |
| `finance.set_budget` | 1 | 1 |
| `finance.trial_balance` | 1 | 1 |
| `hr.attendance_report` | 1 | 1 |
| `hr.employee_lookup` | 1 | 1 |
| `hr.headcount` | 1 | 1 |
| `hr.leave_balance` | 1 | 1 |
| `hr.list_employees` | 1 | 1 |
| `hr.list_leave` | 1 | 1 |
| `hr.my_payslips` | 1 | 1 |
| `hr.new_joiners` | 1 | 1 |
| `hr.on_leave` | 2 | 2 |
| `hr.onboarding_status` | 1 | 1 |
| `hr.payroll_summary` | 1 | 1 |
| `hr.recruitment_pipeline` | 1 | 1 |
| `hr.request_leave` | 2 | 2 |
| `integrations.status` | 1 | 1 |
| `knowledge.ask` | 2 | 2 |
| `operations.bottlenecks` | 1 | 1 |
| `operations.delayed_projects` | 1 | 1 |
| `operations.kpis` | 1 | 1 |
| `operations.weekly_report` | 1 | 1 |
| `platform.attention` | 1 | 1 |
| `platform.capabilities` | 1 | 1 |
| `procurement.compare_quotations` | 1 | 1 |
| `procurement.create_purchase_order` | 1 | 1 |
| `procurement.create_requisition` | 1 | 1 |
| `procurement.issue_purchase_order` | 1 | 1 |
| `procurement.list_purchase_orders` | 1 | 1 |
| `procurement.list_quotations` | 1 | 1 |
| `procurement.list_requisitions` | 1 | 1 |
| `procurement.list_suppliers` | 1 | 1 |
| `procurement.overdue_deliveries` | 1 | 1 |
| `procurement.spend_analysis` | 1 | 1 |
| `procurement.submit_requisition` | 1 | 1 |
| `procurement.supplier_performance` | 1 | 1 |
| `procurement.supplier_profile` | 1 | 1 |
| `projects.create_task` | 1 | 1 |
| `projects.resource_allocation` | 1 | 1 |
| `projects.status` | 1 | 0 |
| `projects.tasks_due` | 1 | 1 |
| `sales.customer_summary` | 1 | 1 |
| `sales.pipeline` | 1 | 1 |
| `workflows.run` | 1 | 1 |
| `workflows.status` | 1 | 1 |
