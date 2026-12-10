"""Turn computed report data into Markdown and workbook sheets (used by the API downloads and the agent)."""

from __future__ import annotations

from typing import Any

from ..util import fmt_date, fmt_eur
from .export import Column, md_table

Sheet = tuple[str, list[Column], list[dict[str, Any]]]

SUMMARY_COLUMNS: list[Column] = [("metric", "Metric"), ("current", "Current"), ("previous", "Previous"),
                                 ("change_pct", "Change %")]
BUDGET_COLUMNS: list[Column] = [("department", "Department"), ("budget", "Budget"), ("actual", "Actual"),
                                ("variance", "Variance"), ("used_pct", "Used %")]
AGEING_COLUMNS: list[Column] = [("label", "Age"), ("count", "Invoices"), ("amount", "Amount")]
PARTY_COLUMNS: list[Column] = [("counterparty", "Counterparty"), ("invoices", "Invoices"),
                               ("outstanding", "Outstanding"), ("overdue", "Overdue"),
                               ("oldest_days_overdue", "Oldest days overdue")]
ACCOUNT_COLUMNS: list[Column] = [("code", "Account"), ("name", "Name"), ("type", "Type"), ("amount", "Amount")]
MONEY = {"current": "currency", "previous": "currency", "budget": "currency", "actual": "currency",
         "variance": "currency", "amount": "currency", "outstanding": "currency", "overdue": "currency",
         "change_pct": "percent", "used_pct": "percent"}


def financial_sections(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The management report as titled sections, each with a sentence and a table."""
    period = report["period"]
    summary = {row["metric"]: row for row in report["summary"]}
    budget = report["budget"]
    receivable, payable = report["receivables"], report["payables"]
    margin = f" Net margin {report['margin_pct']:g}%." if report.get("margin_pct") is not None else ""
    return [
        {"heading": "Profit and loss",
         "text": f"{period['label']} ({fmt_date(period['start'])} to {fmt_date(period['end'])}), compared with "
                 f"{period['previous_label']}. Revenue {fmt_eur(summary['Revenue']['current'])}, expenses "
                 f"{fmt_eur(summary['Expenses']['current'])}, net profit "
                 f"{fmt_eur(summary['Net profit']['current'])}.{margin}",
         "columns": SUMMARY_COLUMNS, "rows": report["summary"]},
        {"heading": "Revenue and expenses by account", "text": "From the general ledger.",
         "columns": ACCOUNT_COLUMNS, "rows": report["accounts"]},
        {"heading": f"Budget against actual, {budget['label']}",
         "text": f"Actual through {fmt_date(budget['actual_through'])} ({budget['elapsed_pct']:g}% of the quarter "
                 f"elapsed). Total budget {fmt_eur(budget['totals']['budget'])}, actual "
                 f"{fmt_eur(budget['totals']['actual'])}. {budget['note']}",
         "columns": BUDGET_COLUMNS, "rows": budget["departments"]},
        {"heading": "Receivables ageing",
         "text": f"Outstanding {fmt_eur(receivable['total_outstanding'])}, of which "
                 f"{fmt_eur(receivable['total_overdue'])} is overdue ({receivable['overdue_count']} invoices).",
         "columns": AGEING_COLUMNS, "rows": receivable["buckets"]},
        {"heading": "Largest overdue receivables", "text": "Customers with overdue balances.",
         "columns": PARTY_COLUMNS, "rows": [c for c in receivable["by_counterparty"] if c["overdue"] > 0][:8]},
        {"heading": "Payables ageing",
         "text": f"Outstanding {fmt_eur(payable['total_outstanding'])}, of which "
                 f"{fmt_eur(payable['total_overdue'])} is overdue ({payable['overdue_count']} invoices).",
         "columns": AGEING_COLUMNS, "rows": payable["buckets"]},
    ]


def weekly_sections(report: dict[str, Any]) -> list[dict[str, Any]]:
    tasks, deliveries, approvals = report["tasks"], report["deliveries"], report["approvals"]
    projects = report["projects"]
    return [
        {"heading": "Tasks",
         "text": f"{tasks['completed']} completed, {tasks['due']} due in the period, {tasks['created']} created; "
                 f"{tasks['overdue']} open tasks are overdue.",
         "columns": [("metric", "Metric"), ("value", "Value")],
         "rows": [{"metric": k.replace("_", " ").capitalize(), "value": v} for k, v in tasks.items()]},
        {"heading": "Deliveries",
         "text": f"{deliveries['received']} received ({deliveries['received_late']} late); "
                 f"{deliveries['overdue']} deliveries are overdue.",
         "columns": [("metric", "Metric"), ("value", "Value")],
         "rows": [{"metric": k.replace("_", " ").capitalize(), "value": v} for k, v in deliveries.items()]},
        {"heading": "Approvals",
         "text": f"{approvals['submitted']} submitted, {approvals['approved']} approved, {approvals['rejected']} "
                 f"rejected; {approvals['pending']} are pending.",
         "columns": [("metric", "Metric"), ("value", "Value")],
         "rows": [{"metric": k.replace("_", " ").capitalize(), "value": v} for k, v in approvals.items()]},
        {"heading": "Delayed projects",
         "text": f"{projects['active']} active projects; {len(projects['delayed'])} delayed.",
         "columns": [("name", "Project"), ("days_late", "Days late"), ("lead", "Lead")],
         "rows": projects["delayed"]},
        {"heading": "Bottlenecks", "text": "Where work is stuck, most severe first.",
         "columns": [("severity", "Severity"), ("title", "Finding"), ("detail", "Detail")],
         "rows": report["bottlenecks"]},
    ]


def to_markdown(title: str, sections: list[dict[str, Any]], footer: str | None = None) -> str:
    parts = [f"# {title}", ""]
    for section in sections:
        parts += [f"## {section['heading']}", "", section["text"], ""]
        if section["rows"]:
            parts += [md_table(section["columns"], section["rows"], MONEY), ""]
    if footer:
        parts += ["---", footer, ""]
    return "\n".join(parts)


def to_sheets(sections: list[dict[str, Any]]) -> list[Sheet]:
    return [(section["heading"].split(",")[0][:31], section["columns"], section["rows"]) for section in sections]
