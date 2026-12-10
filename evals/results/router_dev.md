# Router development set

Set: `evals/router_dev.jsonl` (197 phrasings; 63 of 65 tools have at least one phrasing).

Engine: deterministic rules (no language model). Confidence threshold: 0.6.

**Development set: the rules were tuned with these phrasings in view. It is not a held-out test.**

| Measure | Result |
| --- | --- |
| Overall accuracy | 197 / 197 (100.0%) |
| Requests that name a capability, routed to the right tool | 189 / 189 (100.0%) |
| ... routed to a **wrong tool** | 0 / 189 (0.0%) |
| ... **declined** although a tool exists | 0 / 189 (0.0%) |
| Out-of-scope requests declined | 8 / 8 (100.0%) |
| Out-of-scope requests acted on | 0 / 8 (0.0%) |

No misses on this set.

## Per tool

| Tool | Phrasings | Correct |
| --- | --- | --- |
| `approvals.decide` | 2 | 2 |
| `approvals.my_queue` | 3 | 3 |
| `approvals.request_status` | 2 | 2 |
| `cross.department_scorecards` | 2 | 2 |
| `cross.headcount_vs_revenue` | 4 | 4 |
| `cross.recruitment_vs_budget` | 4 | 4 |
| `cross.supplier_risk` | 4 | 4 |
| `documents.search` | 2 | 2 |
| `finance.ageing` | 4 | 4 |
| `finance.budget_vs_actual` | 6 | 6 |
| `finance.create_invoice` | 2 | 2 |
| `finance.department_spending` | 3 | 3 |
| `finance.financial_report` | 5 | 5 |
| `finance.list_expenses` | 3 | 3 |
| `finance.list_invoices` | 7 | 7 |
| `finance.overview` | 5 | 5 |
| `finance.record_expense` | 3 | 3 |
| `finance.record_payment` | 2 | 2 |
| `finance.set_budget` | 2 | 2 |
| `finance.trial_balance` | 2 | 2 |
| `finance.update_invoice_status` | 2 | 2 |
| `hr.attendance_report` | 4 | 4 |
| `hr.employee_lookup` | 3 | 3 |
| `hr.headcount` | 3 | 3 |
| `hr.leave_balance` | 3 | 3 |
| `hr.list_employees` | 2 | 2 |
| `hr.list_leave` | 3 | 3 |
| `hr.my_payslips` | 2 | 2 |
| `hr.new_joiners` | 5 | 5 |
| `hr.on_leave` | 6 | 6 |
| `hr.onboarding_status` | 2 | 2 |
| `hr.payroll_summary` | 3 | 3 |
| `hr.recruitment_pipeline` | 3 | 3 |
| `hr.request_leave` | 3 | 3 |
| `integrations.status` | 2 | 2 |
| `knowledge.ask` | 2 | 2 |
| `operations.bottlenecks` | 4 | 4 |
| `operations.delayed_projects` | 4 | 4 |
| `operations.kpis` | 2 | 2 |
| `operations.weekly_report` | 4 | 4 |
| `platform.attention` | 2 | 2 |
| `platform.capabilities` | 2 | 2 |
| `procurement.compare_quotations` | 5 | 5 |
| `procurement.create_purchase_order` | 4 | 4 |
| `procurement.create_requisition` | 5 | 5 |
| `procurement.issue_purchase_order` | 2 | 2 |
| `procurement.list_purchase_orders` | 5 | 5 |
| `procurement.list_quotations` | 2 | 2 |
| `procurement.list_requisitions` | 3 | 3 |
| `procurement.list_suppliers` | 2 | 2 |
| `procurement.overdue_deliveries` | 3 | 3 |
| `procurement.spend_analysis` | 3 | 3 |
| `procurement.submit_requisition` | 1 | 1 |
| `procurement.supplier_performance` | 2 | 2 |
| `procurement.supplier_profile` | 2 | 2 |
| `projects.create_task` | 2 | 2 |
| `projects.resource_allocation` | 2 | 2 |
| `projects.status` | 2 | 2 |
| `projects.tasks_due` | 3 | 3 |
| `sales.customer_summary` | 2 | 2 |
| `sales.pipeline` | 2 | 2 |
| `workflows.run` | 2 | 2 |
| `workflows.status` | 2 | 2 |
