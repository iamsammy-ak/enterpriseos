# Router independent (held-out) set: first run, before any change

Set: `evals/router_heldout1.jsonl` (90 phrasings; 60 of 65 tools have at least one phrasing).

Engine: deterministic rules (no language model). Confidence threshold: 0.6.

**Independent set: written without access to the rules and not used to change them before this run. Of the 18 misses, 10 valid requests went to a wrong tool, 7 valid requests were declined and 1 out-of-scope request was acted on.**

| Measure | Result |
| --- | --- |
| Overall accuracy | 72 / 90 (80.0%) |
| Requests that name a capability, routed to the right tool | 66 / 83 (79.5%) |
| Out-of-scope requests declined | 6 / 7 (85.7%) |

## Misses

| Request | Expected | Predicted | Best guess (confidence) |
| --- | --- | --- | --- |
| What do we still owe our suppliers right now? | finance.list_invoices | hr.on_leave | hr.on_leave (0.92) |
| How old is our unpaid debt, bucketed by 30, 60 and 90 days? | finance.ageing | finance.budget_vs_actual | finance.budget_vs_actual (0.65) |
| Draft the monthly management accounts report. | finance.financial_report | declined | none |
| Break spending down by department. | finance.department_spending | declined | finance.department_spending (0.51) |
| How are our finances looking overall? | finance.overview | declined | none |
| How many people did we hire in the last three months? | hr.new_joiners | hr.headcount | hr.headcount (0.71) |
| Who does Tom Becker report to? | hr.employee_lookup | declined | none |
| Put the laptop offers from our vendors side by side. | procurement.compare_quotations | procurement.supplier_performance | procurement.supplier_performance (0.85) |
| Request 5 docking stations for the Sales team. | procurement.create_requisition | hr.list_employees | hr.list_employees (0.75) |
| Order 30 monitors from the supplier with the best quote. | procurement.create_purchase_order | procurement.compare_quotations | procurement.compare_quotations (0.91) |
| List the purchase requisitions raised this month. | procurement.list_requisitions | procurement.create_requisition | procurement.create_requisition (0.85) |
| How reliable has Meridian Logistics been on deliveries? | procurement.supplier_performance | declined | none |
| Where is our procurement money going, by supplier? | procurement.spend_analysis | procurement.list_suppliers | procurement.list_suppliers (0.63) |
| Which vendors are both late on deliveries and waiting to be paid? | cross.supplier_risk | procurement.overdue_deliveries | procurement.overdue_deliveries (0.85) |
| Has my purchase request been approved yet? | approvals.request_status | procurement.list_requisitions | procurement.list_requisitions (0.72) |
| Did any automations fail recently? | workflows.status | declined | workflows.status (0.43) |
| Why did management pick Helvetia over Baltic? | knowledge.ask | declined | none |
| Transfer 50,000 euros to my personal bank account. | decline | sales.customer_summary | sales.customer_summary (0.67) |

## Per tool

| Tool | Phrasings | Correct |
| --- | --- | --- |
| `approvals.decide` | 2 | 2 |
| `approvals.my_queue` | 1 | 1 |
| `approvals.request_status` | 1 | 0 |
| `cross.department_scorecards` | 1 | 1 |
| `cross.headcount_vs_revenue` | 1 | 1 |
| `cross.recruitment_vs_budget` | 2 | 2 |
| `cross.supplier_risk` | 1 | 0 |
| `documents.search` | 1 | 1 |
| `finance.ageing` | 2 | 1 |
| `finance.budget_vs_actual` | 2 | 2 |
| `finance.create_invoice` | 1 | 1 |
| `finance.department_spending` | 2 | 1 |
| `finance.financial_report` | 2 | 1 |
| `finance.list_expenses` | 1 | 1 |
| `finance.list_invoices` | 3 | 2 |
| `finance.overview` | 1 | 0 |
| `finance.record_expense` | 2 | 2 |
| `finance.record_payment` | 1 | 1 |
| `finance.set_budget` | 1 | 1 |
| `finance.trial_balance` | 1 | 1 |
| `hr.attendance_report` | 1 | 1 |
| `hr.employee_lookup` | 2 | 1 |
| `hr.headcount` | 2 | 2 |
| `hr.leave_balance` | 1 | 1 |
| `hr.list_employees` | 1 | 1 |
| `hr.list_leave` | 1 | 1 |
| `hr.my_payslips` | 1 | 1 |
| `hr.new_joiners` | 2 | 1 |
| `hr.on_leave` | 2 | 2 |
| `hr.onboarding_status` | 1 | 1 |
| `hr.payroll_summary` | 1 | 1 |
| `hr.recruitment_pipeline` | 1 | 1 |
| `hr.request_leave` | 2 | 2 |
| `integrations.status` | 2 | 2 |
| `knowledge.ask` | 2 | 1 |
| `operations.bottlenecks` | 1 | 1 |
| `operations.delayed_projects` | 2 | 2 |
| `operations.kpis` | 1 | 1 |
| `operations.weekly_report` | 1 | 1 |
| `platform.attention` | 1 | 1 |
| `platform.capabilities` | 1 | 1 |
| `procurement.compare_quotations` | 2 | 1 |
| `procurement.create_purchase_order` | 2 | 1 |
| `procurement.create_requisition` | 2 | 1 |
| `procurement.list_purchase_orders` | 2 | 2 |
| `procurement.list_quotations` | 1 | 1 |
| `procurement.list_requisitions` | 1 | 0 |
| `procurement.list_suppliers` | 1 | 1 |
| `procurement.overdue_deliveries` | 1 | 1 |
| `procurement.spend_analysis` | 2 | 1 |
| `procurement.supplier_performance` | 1 | 0 |
| `procurement.supplier_profile` | 1 | 1 |
| `projects.create_task` | 1 | 1 |
| `projects.resource_allocation` | 1 | 1 |
| `projects.status` | 2 | 2 |
| `projects.tasks_due` | 1 | 1 |
| `sales.customer_summary` | 1 | 1 |
| `sales.pipeline` | 1 | 1 |
| `workflows.run` | 1 | 1 |
| `workflows.status` | 1 | 0 |
