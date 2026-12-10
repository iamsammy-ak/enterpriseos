"""Chart of accounts and the journal entries each business event posts (double entry).

The seeder and the finance service both build their postings here, so seeded history and live operations follow
the same accounting.
"""

from __future__ import annotations

from typing import Any

from ..util import r2

# (code, name, type)
CHART = [
    ("1000", "Bank", "asset"),
    ("1100", "Accounts receivable", "asset"),
    ("1200", "VAT receivable", "asset"),
    ("2000", "Accounts payable", "liability"),
    ("2100", "VAT payable", "liability"),
    ("2200", "Employee reimbursements payable", "liability"),
    ("2300", "Payroll liabilities", "liability"),
    ("3000", "Equity", "equity"),
    ("4000", "Revenue: SaaS subscriptions", "revenue"),
    ("4100", "Revenue: hardware", "revenue"),
    ("4200", "Revenue: services", "revenue"),
    ("5000", "Cost of goods: components", "expense"),
    ("5100", "Cost of goods: logistics", "expense"),
    ("6000", "Salaries and wages", "expense"),
    ("6050", "Employer social contributions", "expense"),
    ("6100", "Recruitment", "expense"),
    ("6200", "Cloud and software", "expense"),
    ("6300", "Travel and meals", "expense"),
    ("6400", "Marketing", "expense"),
    ("6500", "Office and facilities", "expense"),
    ("6600", "Professional services", "expense"),
    ("6700", "Training", "expense"),
    ("6800", "Hardware and equipment", "expense"),
    ("6900", "Other operating expenses", "expense"),
]
ACCOUNT_NAMES = {code: name for code, name, _ in CHART}

REVENUE_ACCOUNTS = {"saas": "4000", "hardware_sales": "4100", "services": "4200"}
EXPENSE_ACCOUNTS = {
    "components": "5000", "logistics": "5100", "recruitment": "6100", "cloud": "6200", "software": "6200",
    "travel": "6300", "meals": "6300", "marketing": "6400", "office": "6500", "facilities": "6500",
    "professional_services": "6600", "training": "6700", "hardware": "6800", "other": "6900",
}
EXPENSE_CATEGORIES = sorted(EXPENSE_ACCOUNTS)
REVENUE_CATEGORIES = sorted(REVENUE_ACCOUNTS)
PAYROLL_ACCOUNTS = ("6000", "6050")

Line = tuple[str, float, float]  # (account code, debit, credit)


def category_label(category: str | None) -> str:
    return (category or "other").replace("_", " ").capitalize()


def invoice_lines(invoice: dict[str, Any]) -> list[Line]:
    """Posting for an invoice leaving draft: receivable/revenue/VAT (AR) or expense/VAT/payable (AP)."""
    net, vat, total = r2(invoice["net"]), r2(invoice["vat"]), r2(invoice["total"])
    if invoice["type"] == "AR":
        account = REVENUE_ACCOUNTS.get(invoice.get("category") or "", "4200")
        lines = [("1100", total, 0.0), (account, 0.0, net)]
        if vat:
            lines.append(("2100", 0.0, vat))
        return lines
    account = EXPENSE_ACCOUNTS.get(invoice.get("category") or "", "6900")
    lines = [(account, net, 0.0), ("2000", 0.0, total)]
    if vat:
        lines.insert(1, ("1200", vat, 0.0))
    return lines


def payment_lines(invoice_type: str, amount: float) -> list[Line]:
    """Money in settles a receivable; money out settles a payable. Internal record only: no bank is involved."""
    amount = r2(amount)
    if invoice_type == "AR":
        return [("1000", amount, 0.0), ("1100", 0.0, amount)]
    return [("2000", amount, 0.0), ("1000", 0.0, amount)]


def expense_lines(category: str, amount: float) -> list[Line]:
    """An approved employee expense: cost against the reimbursement liability."""
    amount = r2(amount)
    return [(EXPENSE_ACCOUNTS.get(category, "6900"), amount, 0.0), ("2200", 0.0, amount)]


def reimbursement_lines(amount: float) -> list[Line]:
    amount = r2(amount)
    return [("2200", amount, 0.0), ("1000", 0.0, amount)]


def payroll_lines(gross: float, employer_cost: float, net: float) -> list[Line]:
    """A payroll run (simulated administrative record): wages and contributions against bank and liabilities."""
    gross, employer_cost, net = r2(gross), r2(employer_cost), r2(net)
    contributions = r2(employer_cost - gross)
    return [("6000", gross, 0.0), ("6050", contributions, 0.0), ("1000", 0.0, net),
            ("2300", 0.0, r2(gross + contributions - net))]


def reverse(lines: list[Line]) -> list[Line]:
    return [(account, credit, debit) for account, debit, credit in lines]


def balanced(lines: list[Line]) -> bool:
    return abs(sum(debit for _, debit, _ in lines) - sum(credit for _, _, credit in lines)) < 0.005
