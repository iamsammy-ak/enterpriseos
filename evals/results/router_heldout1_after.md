# Router independent set, re-run after it was used to improve the rules

Set: `evals/router_heldout1.jsonl` (90 phrasings; 60 of 65 tools have at least one phrasing).

Engine: deterministic rules (no language model). Confidence threshold: 0.6.

**This set was held out for its first run only. The rules have since been changed in response to its misses, so this run no longer measures how the recogniser handles unseen wording.**

| Measure | Result |
| --- | --- |
| Overall accuracy | 90 / 90 (100.0%) |
| Requests that name a capability, routed to the right tool | 83 / 83 (100.0%) |
| ... routed to a **wrong tool** | 0 / 83 (0.0%) |
| ... **declined** although a tool exists | 0 / 83 (0.0%) |
| Out-of-scope requests declined | 7 / 7 (100.0%) |
| Out-of-scope requests acted on | 0 / 7 (0.0%) |

No misses on this set.

## Per tool

| Tool | Phrasings | Correct |
| --- | --- | --- |
| `approvals.decide` | 2 | 2 |
| `approvals.my_queue` | 1 | 1 |
| `approvals.request_status` | 1 | 1 |
| `cross.department_scorecards` | 1 | 1 |
| `cross.headcount_vs_revenue` | 1 | 1 |
| `cross.recruitment_vs_budget` | 2 | 2 |
| `cross.supplier_risk` | 1 | 1 |
| `documents.search` | 1 | 1 |
| `finance.ageing` | 2 | 2 |
| `finance.budget_vs_actual` | 2 | 2 |
| `finance.create_invoice` | 1 | 1 |
| `finance.department_spending` | 2 | 2 |
| `finance.financial_report` | 2 | 2 |
| `finance.list_expenses` | 1 | 1 |
| `finance.list_invoices` | 3 | 3 |
| `finance.overview` | 1 | 1 |
| `finance.record_expense` | 2 | 2 |
| `finance.record_payment` | 1 | 1 |
| `finance.set_budget` | 1 | 1 |
| `finance.trial_balance` | 1 | 1 |
| `hr.attendance_report` | 1 | 1 |
| `hr.employee_lookup` | 2 | 2 |
| `hr.headcount` | 2 | 2 |
| `hr.leave_balance` | 1 | 1 |
| `hr.list_employees` | 1 | 1 |
| `hr.list_leave` | 1 | 1 |
| `hr.my_payslips` | 1 | 1 |
| `hr.new_joiners` | 2 | 2 |
| `hr.on_leave` | 2 | 2 |
| `hr.onboarding_status` | 1 | 1 |
| `hr.payroll_summary` | 1 | 1 |
| `hr.recruitment_pipeline` | 1 | 1 |
| `hr.request_leave` | 2 | 2 |
| `integrations.status` | 2 | 2 |
| `knowledge.ask` | 2 | 2 |
| `operations.bottlenecks` | 1 | 1 |
| `operations.delayed_projects` | 2 | 2 |
| `operations.kpis` | 1 | 1 |
| `operations.weekly_report` | 1 | 1 |
| `platform.attention` | 1 | 1 |
| `platform.capabilities` | 1 | 1 |
| `procurement.compare_quotations` | 2 | 2 |
| `procurement.create_purchase_order` | 2 | 2 |
| `procurement.create_requisition` | 2 | 2 |
| `procurement.list_purchase_orders` | 2 | 2 |
| `procurement.list_quotations` | 1 | 1 |
| `procurement.list_requisitions` | 1 | 1 |
| `procurement.list_suppliers` | 1 | 1 |
| `procurement.overdue_deliveries` | 1 | 1 |
| `procurement.spend_analysis` | 2 | 2 |
| `procurement.supplier_performance` | 1 | 1 |
| `procurement.supplier_profile` | 1 | 1 |
| `projects.create_task` | 1 | 1 |
| `projects.resource_allocation` | 1 | 1 |
| `projects.status` | 2 | 2 |
| `projects.tasks_due` | 1 | 1 |
| `sales.customer_summary` | 1 | 1 |
| `sales.pipeline` | 1 | 1 |
| `workflows.run` | 1 | 1 |
| `workflows.status` | 1 | 1 |
