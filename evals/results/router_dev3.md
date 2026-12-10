# Router development set

Set: `evals/router_dev3.jsonl` (62 phrasings; 53 of 65 tools have at least one phrasing).

Engine: deterministic rules (no language model). Confidence threshold: 0.6.

**Development set: the rules were tuned with these phrasings in view. It is not a held-out test.**

| Measure | Result |
| --- | --- |
| Overall accuracy | 61 / 62 (98.4%) |
| Requests that name a capability, routed to the right tool | 53 / 54 (98.2%) |
| ... routed to a **wrong tool** | 0 / 54 (0.0%) |
| ... **declined** although a tool exists | 1 / 54 (1.8%) |
| Out-of-scope requests declined | 8 / 8 (100.0%) |
| Out-of-scope requests acted on | 0 / 8 (0.0%) |

## Misses

| Request | Expected | Outcome | Predicted | Best guess (confidence) |
| --- | --- | --- | --- | --- |
| Account overview for Porto Urban Development | sales.customer_summary | declined | declined | hr.employee_lookup (0.46) |

## Per tool

| Tool | Phrasings | Correct |
| --- | --- | --- |
| `approvals.decide` | 1 | 1 |
| `approvals.my_queue` | 1 | 1 |
| `approvals.request_status` | 1 | 1 |
| `cross.headcount_vs_revenue` | 1 | 1 |
| `cross.recruitment_vs_budget` | 1 | 1 |
| `cross.supplier_risk` | 1 | 1 |
| `documents.search` | 1 | 1 |
| `finance.ageing` | 1 | 1 |
| `finance.budget_vs_actual` | 1 | 1 |
| `finance.create_invoice` | 1 | 1 |
| `finance.department_spending` | 1 | 1 |
| `finance.financial_report` | 1 | 1 |
| `finance.list_expenses` | 1 | 1 |
| `finance.list_invoices` | 2 | 2 |
| `finance.overview` | 1 | 1 |
| `finance.record_expense` | 1 | 1 |
| `finance.record_payment` | 1 | 1 |
| `hr.attendance_report` | 1 | 1 |
| `hr.employee_lookup` | 1 | 1 |
| `hr.headcount` | 1 | 1 |
| `hr.leave_balance` | 1 | 1 |
| `hr.list_employees` | 1 | 1 |
| `hr.list_leave` | 1 | 1 |
| `hr.new_joiners` | 1 | 1 |
| `hr.on_leave` | 1 | 1 |
| `hr.payroll_summary` | 1 | 1 |
| `hr.recruitment_pipeline` | 1 | 1 |
| `hr.request_leave` | 1 | 1 |
| `integrations.status` | 1 | 1 |
| `knowledge.ask` | 1 | 1 |
| `operations.bottlenecks` | 1 | 1 |
| `operations.delayed_projects` | 1 | 1 |
| `operations.weekly_report` | 1 | 1 |
| `platform.attention` | 1 | 1 |
| `procurement.compare_quotations` | 1 | 1 |
| `procurement.create_purchase_order` | 1 | 1 |
| `procurement.create_requisition` | 1 | 1 |
| `procurement.list_purchase_orders` | 1 | 1 |
| `procurement.list_quotations` | 1 | 1 |
| `procurement.list_requisitions` | 1 | 1 |
| `procurement.list_suppliers` | 1 | 1 |
| `procurement.overdue_deliveries` | 1 | 1 |
| `procurement.spend_analysis` | 1 | 1 |
| `procurement.supplier_performance` | 1 | 1 |
| `procurement.supplier_profile` | 1 | 1 |
| `projects.create_task` | 1 | 1 |
| `projects.resource_allocation` | 1 | 1 |
| `projects.status` | 1 | 1 |
| `projects.tasks_due` | 1 | 1 |
| `sales.customer_summary` | 1 | 0 |
| `sales.pipeline` | 1 | 1 |
| `workflows.run` | 1 | 1 |
| `workflows.status` | 1 | 1 |
