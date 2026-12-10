"""The import pipeline shared by file import, Google Sheets, REST pull and the agent's attachments.

upload -> pick sheet -> choose record type -> map columns (automatic by header similarity, manual override) ->
validation preview with row-level errors -> import in one transaction -> an import batch that can be undone.

Rows are written through the same services as everything else (so permissions and approval policies apply) and
are tagged ``source = 'import:<batch>'``. Importing is idempotent on natural keys: a row whose key already exists
is skipped, so importing the same file twice creates nothing the second time.
"""

from __future__ import annotations

import json
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from ..connectors.tabular import MAX_ROWS, Sheet, read_csv, read_xlsx
from ..errors import Conflict, DomainError, Invalid, NotFound, TooLarge
from ..permissions import Principal
from ..store.db import dumps, loads
from ..util import fold, new_id, parse_amount, parse_date
from . import ledger, sources
from .base import Service

# record type -> spec. Fields: (key, label, required, header aliases).
SPECS: dict[str, dict[str, Any]] = {
    "invoices": {
        "label": "Invoices", "permission": "imports.finance",
        "fields": [("number", "Invoice number", True, ["invoice number", "invoice no", "invoice", "inv no",
                                                       "document number", "number", "reference"]),
                   ("counterparty", "Customer or supplier", True, ["customer", "supplier", "vendor", "counterparty",
                                                                   "company", "client", "name", "bill to"]),
                   ("issue_date", "Issue date", True, ["issue date", "invoice date", "date", "issued"]),
                   ("net", "Net amount", True, ["net", "net amount", "amount", "subtotal", "amount net"]),
                   ("type", "Type (AR or AP)", False, ["type", "kind", "direction", "ar ap"]),
                   ("due_date", "Due date", False, ["due date", "due", "payment due"]),
                   ("vat", "VAT amount", False, ["vat", "tax", "vat amount"]),
                   ("category", "Category", False, ["category", "account"]),
                   ("department", "Department", False, ["department", "cost centre", "cost center"]),
                   ("description", "Description", False, ["description", "memo", "text", "details"]),
                   ("status", "Status", False, ["status", "state"])],
        "key": "type + number + counterparty"},
    "expenses": {
        "label": "Expenses", "permission": "imports.finance",
        "fields": [("employee", "Employee (email or name)", True, ["employee", "email", "employee email", "name",
                                                                   "submitted by", "person"]),
                   ("date", "Date", True, ["date", "expense date", "day"]),
                   ("amount", "Amount", True, ["amount", "total", "value", "eur"]),
                   ("description", "Description", True, ["description", "purpose", "memo", "merchant", "details"]),
                   ("category", "Category", False, ["category", "type", "kind"])],
        "key": "employee + date + amount + description"},
    "employees": {
        "label": "Employees", "permission": "imports.hr",
        "fields": [("name", "Full name", True, ["name", "full name", "employee", "employee name"]),
                   ("email", "Email", True, ["email", "e-mail", "work email", "mail"]),
                   ("department", "Department", True, ["department", "dept", "team", "unit"]),
                   ("title", "Job title", False, ["title", "job title", "position", "role"]),
                   ("hire_date", "Hire date", False, ["hire date", "start date", "joined", "hired"]),
                   ("location", "Location", False, ["location", "office", "site", "city"]),
                   ("salary", "Annual salary", False, ["salary", "annual salary", "base salary"])],
        "key": "email"},
    "suppliers": {
        "label": "Suppliers", "permission": "imports.procurement",
        "fields": [("name", "Supplier name", True, ["name", "supplier", "supplier name", "vendor", "company"]),
                   ("country", "Country", False, ["country"]), ("city", "City", False, ["city", "town"]),
                   ("category", "Category", False, ["category", "type"]),
                   ("supplies", "Supplies", False, ["supplies", "products", "goods", "description"]),
                   ("payment_terms_days", "Payment terms (days)", False, ["payment terms", "terms", "net days",
                                                                         "payment terms days"]),
                   ("contact_email", "Contact email", False, ["email", "contact", "contact email"])],
        "key": "name"},
    "customers": {
        "label": "Customers", "permission": "imports.finance",
        "fields": [("name", "Customer name", True, ["name", "customer", "customer name", "account", "company"]),
                   ("country", "Country", False, ["country"]), ("city", "City", False, ["city", "town"]),
                   ("industry", "Industry", False, ["industry", "sector"]),
                   ("payment_terms_days", "Payment terms (days)", False, ["payment terms", "terms", "net days"])],
        "key": "name"},
    "purchase_orders": {
        "label": "Purchase orders", "permission": "imports.procurement",
        "fields": [("supplier", "Supplier", True, ["supplier", "vendor", "supplier name"]),
                   ("description", "Description", True, ["description", "item", "product", "title"]),
                   ("quantity", "Quantity", True, ["quantity", "qty", "units"]),
                   ("unit_price", "Unit price", True, ["unit price", "price", "price per unit", "unit cost"]),
                   ("reference", "External reference", False, ["reference", "po number", "number", "order number"]),
                   ("department", "Department", False, ["department", "dept"])],
        "key": "supplier + description + quantity + unit price",
        "note": "Imported purchase orders enter as drafts and go through this system's approval."},
    "budgets": {
        "label": "Budgets", "permission": "imports.finance",
        "fields": [("department", "Department", True, ["department", "dept", "cost centre"]),
                   ("category", "Category", True, ["category", "line", "budget line"]),
                   ("fiscal_year", "Fiscal year", True, ["fiscal year", "year", "fy"]),
                   ("quarter", "Quarter", True, ["quarter", "q", "qtr"]),
                   ("amount", "Amount", True, ["amount", "budget", "value"])],
        "key": "department + category + year + quarter",
        "note": "Each imported budget line is submitted for approval; budgets change only when approved."},
}
ERROR_LIMIT = 200


def norm(text: str) -> str:
    return " ".join(fold(str(text)).replace("_", " ").replace("-", " ").replace(".", " ").split())


def suggest_mapping(record_type: str, headers: list[str]) -> dict[str, str]:
    """Map each field to the most similar unused header (exact alias first, then string similarity)."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for key, label, _, aliases in SPECS[record_type]["fields"]:
        candidates = [norm(key), norm(label), *aliases]
        best, best_score = None, 0.0
        for header in headers:
            if header in used:
                continue
            name = norm(header)
            score = 1.0 if name in candidates else max(SequenceMatcher(None, name, c).ratio() for c in candidates)
            if score > best_score:
                best, best_score = header, score
        if best is not None and best_score >= 0.82:
            mapping[key] = best
            used.add(best)
    return mapping


def detect_type(headers: list[str]) -> str | None:
    """The record type whose required fields the headers cover best."""
    best, best_score = None, 0.0
    for record_type, spec in SPECS.items():
        mapping = suggest_mapping(record_type, headers)
        required = [key for key, _, needed, _ in spec["fields"] if needed]
        covered = sum(1 for key in required if key in mapping)
        score = covered / len(required) + 0.05 * len(mapping) / len(spec["fields"])
        if covered == len(required):
            score += 1.0
        if score > best_score:
            best, best_score = record_type, score
    return best if best_score >= 0.6 else None


class ImportService(Service):
    module = "integrations"

    # ------------------------------------------------------------------ staging
    def _path(self, batch_id: str) -> Path:
        return self.core.settings.staging_dir / f"{batch_id}.json"

    def _sheets(self, batch_id: str) -> list[Sheet]:
        path = self._path(batch_id)
        if not path.is_file():
            raise Conflict("The uploaded data is no longer available; upload the file again.")
        return json.loads(path.read_text(encoding="utf-8"))

    def record_types(self, p: Principal) -> list[dict[str, Any]]:
        """What can be imported, with fields, and whether the caller may import it."""
        self.require(p, "integrations.view", action="imports.read", what="see import options")
        return [{"key": key, "label": spec["label"], "permission": spec["permission"],
                 "allowed": p.can(spec["permission"]), "natural_key": spec["key"], "note": spec.get("note"),
                 "fields": [{"key": k, "label": label, "required": required}
                            for k, label, required, _ in spec["fields"]]} for key, spec in SPECS.items()]

    def _require_importer(self, p: Principal, action: str) -> None:
        self.require(p, "imports.finance", "imports.hr", "imports.procurement", action=action,
                     what="import data")

    def stage(self, p: Principal, filename: str, content: bytes, connector: str = "file") -> dict[str, Any]:
        """Parse an uploaded .csv or .xlsx file and keep its rows for mapping."""
        self._require_importer(p, "imports.upload")
        name = Path(filename or "upload").name
        ext = Path(name).suffix.lower()
        if len(content) > self.core.settings.max_upload_bytes:
            raise TooLarge(f"The file is larger than {self.core.settings.max_upload_mb} MB.")
        if not content:
            raise Invalid("The file is empty.")
        if ext == ".csv":
            sheets = read_csv(content, Path(name).stem)
        elif ext == ".xlsx":
            sheets = read_xlsx(content)
        else:
            raise Invalid("Only .csv and .xlsx files can be imported.")
        return self._store(p, name, sheets, connector)

    def stage_rows(self, p: Principal, filename: str, rows: list[dict[str, Any]], connector: str) -> dict[str, Any]:
        """Stage rows fetched by a connector (published sheet, REST endpoint) for the same mapping flow."""
        self._require_importer(p, "imports.upload")
        headers: list[str] = []
        for row in rows[:MAX_ROWS]:
            for key in row:
                if key not in headers:
                    headers.append(str(key))
        return self._store(p, filename, [{"name": "records", "headers": headers, "rows": rows[:MAX_ROWS]}],
                           connector)

    def _store(self, p: Principal, name: str, sheets: list[Sheet], connector: str) -> dict[str, Any]:
        batch_id = new_id("imp")
        self._path(batch_id).write_text(json.dumps(sheets, default=str), encoding="utf-8")
        first = sheets[0]
        record_type = detect_type(first["headers"])
        mapping = suggest_mapping(record_type, first["headers"]) if record_type else {}
        with self.db.transaction():
            self.db.insert("import_batches", {
                "id": batch_id, "company_id": p.company_id, "connector": connector, "filename": name[:200],
                "sheets": dumps([{"name": s["name"], "rows": len(s["rows"]), "columns": len(s["headers"])}
                                 for s in sheets]),
                "sheet": first["name"], "record_type": record_type, "status": "staged", "mapping": dumps(mapping),
                "total_rows": len(first["rows"]), "created_by": p.user_id, "created_by_name": p.name,
                "created_at": self.now()})
            self.audit(p, "imports.upload", record_type="import_batch", record_id=batch_id, record_label=name,
                       detail=f"{len(first['rows'])} rows staged from {connector}; detected "
                              f"{record_type or 'no record type'}.")
        return self.get(p, batch_id)

    def _batch(self, p: Principal, batch_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM import_batches WHERE id = ? AND company_id = ?", (batch_id, p.company_id))
        if row is None:
            raise NotFound("Import")
        for key, default in (("sheets", []), ("mapping", {}), ("errors", [])):
            row[key] = loads(row[key], default)
        row["simulated"] = False
        return row

    def get(self, p: Principal, batch_id: str, sheet: str | None = None) -> dict[str, Any]:
        """A batch; while staged it includes the headers, sample rows and the suggested mapping."""
        self._require_importer(p, "imports.read")
        batch = self._batch(p, batch_id)
        batch["headers"], batch["sample"], batch["suggested_mapping"] = [], [], batch["mapping"]
        if batch["status"] == "staged" and self._path(batch_id).is_file():
            sheets = self._sheets(batch_id)
            chosen = next((s for s in sheets if s["name"] == (sheet or batch["sheet"])), sheets[0])
            switched = chosen["name"] != batch["sheet"]
            batch["sheet"] = chosen["name"]
            batch["headers"] = chosen["headers"]
            batch["sample"] = chosen["rows"][:8]
            batch["total_rows"] = len(chosen["rows"])
            if switched or not batch["mapping"]:
                detected = detect_type(chosen["headers"]) if switched else (
                    batch["record_type"] or detect_type(chosen["headers"]))
                batch["record_type"] = detected
                batch["suggested_mapping"] = suggest_mapping(detected, chosen["headers"]) if detected else {}
        batch["can_undo"] = batch["status"] == "imported"
        return batch

    def list(self, p: Principal, status: str | None = None) -> list[dict[str, Any]]:
        self._require_importer(p, "imports.read")
        where = "company_id = ?" + (" AND status = ?" if status else "")
        rows = self.db.all(f"SELECT * FROM import_batches WHERE {where} ORDER BY created_at DESC, rowid DESC "
                           "LIMIT 100", [p.company_id, *([status] if status else [])])
        for row in rows:
            for key, default in (("sheets", []), ("mapping", {}), ("errors", [])):
                row[key] = loads(row[key], default)
            row["can_undo"] = row["status"] == "imported"
        return rows

    # ------------------------------------------------------------------ validation
    def _lookups(self, company_id: str) -> dict[str, dict[str, str]]:
        db = self.db
        people = db.all("SELECT id, name, email FROM employees WHERE company_id = ? AND status = 'active'",
                        (company_id,))
        return {
            "departments": {norm(r["name"]): r["id"] for r in db.all(
                "SELECT id, name FROM departments WHERE company_id = ?", (company_id,))},
            "suppliers": {norm(r["name"]): r["id"] for r in db.all(
                "SELECT id, name FROM suppliers WHERE company_id = ?", (company_id,))},
            "customers": {norm(r["name"]): r["id"] for r in db.all(
                "SELECT id, name FROM customers WHERE company_id = ?", (company_id,))},
            "employees": {**{norm(r["name"]): r["id"] for r in people}, **{r["email"].lower(): r["id"]
                                                                          for r in people}},
            "emails": {r["email"].lower(): r["id"] for r in db.all(
                "SELECT id, email FROM employees WHERE company_id = ?", (company_id,))},
        }

    def _existing(self, company_id: str, record_type: str) -> set[tuple[Any, ...]]:
        db = self.db
        if record_type == "invoices":
            return {(r["type"], str(r["number"]).lower(), norm(r["counterparty"])) for r in db.all(
                "SELECT type, number, counterparty FROM invoices WHERE company_id = ?", (company_id,))}
        if record_type == "expenses":
            return {(r["employee_id"], r["date"], round(r["amount"], 2), norm(r["description"])) for r in db.all(
                "SELECT employee_id, date, amount, description FROM expenses WHERE company_id = ?", (company_id,))}
        if record_type == "employees":
            return {(r["email"].lower(),) for r in db.all("SELECT email FROM employees WHERE company_id = ?",
                                                          (company_id,))}
        if record_type in ("suppliers", "customers"):
            return {(norm(r["name"]),) for r in db.all(f"SELECT name FROM {record_type} WHERE company_id = ?",
                                                       (company_id,))}
        if record_type == "purchase_orders":
            return {(r["supplier_id"], norm(r["description"]), round(r["quantity"], 2), round(r["unit_price"], 2))
                    for r in db.all("SELECT o.supplier_id, l.description, l.quantity, l.unit_price FROM po_lines l "
                                    "JOIN purchase_orders o ON o.id = l.po_id WHERE o.company_id = ?", (company_id,))}
        return {(r["department_id"], r["category"], r["fiscal_year"], r["quarter"]) for r in db.all(
            "SELECT department_id, category, fiscal_year, quarter FROM budgets WHERE company_id = ?", (company_id,))}

    def _convert(self, record_type: str, raw: dict[str, Any], look: dict[str, dict[str, str]]) -> tuple[
            dict[str, Any], list[tuple[str, str]], tuple[Any, ...]]:
        """One source row -> (clean values, [(field, problem)], natural key)."""
        problems: list[tuple[str, str]] = []
        out: dict[str, Any] = {}

        def text(key: str) -> str:
            value = raw.get(key)
            return "" if value is None else str(value).strip()

        def amount(key: str, required: bool = True, positive: bool = True) -> float | None:
            value = parse_amount(raw.get(key))
            if value is None:
                if required or text(key):
                    problems.append((key, f"'{text(key)}' is not a number" if text(key) else "is missing"))
                return None
            if positive and value <= 0:
                problems.append((key, "must be greater than zero"))
                return None
            return round(value, 2)

        def day(key: str, required: bool = True) -> str | None:
            parsed = parse_date(raw.get(key))
            if parsed is None:
                if required or text(key):
                    problems.append((key, f"'{text(key)}' is not a date" if text(key) else "is missing"))
                return None
            return parsed.isoformat()

        def department(key: str = "department", required: bool = False) -> str | None:
            name = text(key)
            if not name:
                if required:
                    problems.append((key, "is missing"))
                return None
            found = look["departments"].get(norm(name)) or (
                look["departments"].get("hr") if norm(name) == "human resources" else None)
            if not found:
                problems.append((key, f"unknown department '{name}'"))
            return found

        key: tuple[Any, ...] = ()
        if record_type == "invoices":
            out["number"], out["counterparty"] = text("number"), text("counterparty")
            for name in ("number", "counterparty"):
                if not out[name]:
                    problems.append((name, "is missing"))
            kind = text("type").upper()
            party = norm(out["counterparty"])
            if kind in ("AR", "RECEIVABLE", "CUSTOMER", "SALES"):
                kind = "AR"
            elif kind in ("AP", "PAYABLE", "SUPPLIER", "PURCHASE", "VENDOR"):
                kind = "AP"
            elif not kind and party in look["suppliers"]:
                kind = "AP"
            elif not kind and party in look["customers"]:
                kind = "AR"
            else:
                problems.append(("type", "cannot tell whether this is a customer (AR) or supplier (AP) invoice"))
            out["type"] = kind
            out["issue_date"], out["due_date"] = day("issue_date"), day("due_date", False)
            out["net"], out["vat"] = amount("net"), amount("vat", False, False)
            out["description"] = text("description") or None
            out["department_id"] = department()
            category = text("category").lower().replace(" ", "_")
            allowed = ledger.REVENUE_CATEGORIES if kind == "AR" else ledger.EXPENSE_CATEGORIES
            if category and category not in allowed:
                problems.append(("category", f"unknown category '{text('category')}'"))
            out["category"] = category or None
            status = text("status").lower()
            if status in ("", "draft"):
                out["status"] = "draft" if status else "sent"
            elif status in ("sent", "open", "unpaid", "outstanding", "posted", "received", "overdue"):
                out["status"] = "sent"
            elif status == "paid":
                out["status"] = "sent"
                out["note"] = "payment status is not imported; record the payment here"
            else:
                problems.append(("status", f"unknown status '{text('status')}'"))
            key = (kind, out["number"].lower(), party)
        elif record_type == "expenses":
            who = text("employee")
            out["employee_id"] = look["employees"].get(who.lower()) or look["employees"].get(norm(who))
            if not out["employee_id"]:
                problems.append(("employee", f"unknown employee '{who}'" if who else "is missing"))
            out["date"], out["amount"] = day("date"), amount("amount")
            out["description"] = text("description")
            if not out["description"]:
                problems.append(("description", "is missing"))
            category = text("category").lower().replace(" ", "_") or "other"
            if category not in ledger.EXPENSE_CATEGORIES:
                problems.append(("category", f"unknown category '{text('category')}'"))
            out["category"] = category
            key = (out["employee_id"], out["date"], out["amount"], norm(out["description"]))
        elif record_type == "employees":
            out["name"], out["email"] = text("name"), text("email").lower()
            if " " not in out["name"]:
                problems.append(("name", "needs a first and last name"))
            if "@" not in out["email"]:
                problems.append(("email", f"'{out['email']}' is not an email address" if out["email"]
                                 else "is missing"))
            out["department_id"] = department(required=True)
            out["title"], out["location"] = text("title") or "Employee", text("location") or None
            out["hire_date"] = day("hire_date", False)
            out["salary"] = amount("salary", False, False) or 0
            key = (out["email"],)
        elif record_type in ("suppliers", "customers"):
            out["name"] = text("name")
            if len(out["name"]) < 2:
                problems.append(("name", "is missing"))
            for name in ("country", "city", "category", "supplies", "industry", "contact_email"):
                if text(name):
                    out[name] = text(name)
            terms = amount("payment_terms_days", False)
            if terms:
                out["payment_terms_days"] = int(terms)
            key = (norm(out["name"]),)
        elif record_type == "purchase_orders":
            name = text("supplier")
            out["supplier_id"] = look["suppliers"].get(norm(name))
            if not out["supplier_id"]:
                problems.append(("supplier", f"unknown supplier '{name}'" if name else "is missing"))
            out["description"] = text("description")
            if not out["description"]:
                problems.append(("description", "is missing"))
            out["quantity"], out["unit_price"] = amount("quantity"), amount("unit_price", True, False)
            out["department_id"], out["reference"] = department(), text("reference") or None
            key = (out["supplier_id"], norm(out["description"]), out["quantity"], out["unit_price"])
        else:
            out["department_id"] = department(required=True)
            category = text("category").lower().replace(" ", "_")
            if category not in ledger.EXPENSE_CATEGORIES:
                problems.append(("category", f"unknown category '{text('category')}'" if category else "is missing"))
            out["category"] = category
            year, quarter = amount("fiscal_year"), amount("quarter")
            out["fiscal_year"] = int(year) if year else None
            out["quarter"] = int(quarter) if quarter else None
            if out["quarter"] not in (1, 2, 3, 4):
                problems.append(("quarter", "must be 1, 2, 3 or 4"))
            out["amount"] = amount("amount")
            key = (out["department_id"], category, out["fiscal_year"], out["quarter"])
        return out, problems, key

    def _check(self, p: Principal, batch_id: str, record_type: str | None, mapping: dict[str, str] | None,
               sheet: str | None) -> dict[str, Any]:
        batch = self._batch(p, batch_id)
        if batch["status"] != "staged":
            raise Conflict(f"This import is already {batch['status']}.")
        sheets = self._sheets(batch_id)
        chosen = next((s for s in sheets if s["name"] == (sheet or batch["sheet"])), sheets[0])
        kind = record_type or batch["record_type"] or detect_type(chosen["headers"])
        if kind not in SPECS:
            raise Invalid("Choose what the rows are: " + ", ".join(SPECS) + ".")
        spec = SPECS[kind]
        chosen_mapping = {k: v for k, v in (mapping or batch["mapping"] or {}).items() if v}
        if not chosen_mapping or (record_type and record_type != batch["record_type"] and mapping is None):
            chosen_mapping = suggest_mapping(kind, chosen["headers"])
        unknown = sorted(set(chosen_mapping.values()) - set(chosen["headers"]))
        if unknown:
            raise Invalid(f"The file has no column called: {', '.join(unknown)}.")
        missing = [label for key, label, required, _ in spec["fields"] if required and key not in chosen_mapping]
        look = self._lookups(p.company_id)
        existing = self._existing(p.company_id, kind)
        seen: set[tuple[Any, ...]] = set()
        valid: list[tuple[int, dict[str, Any]]] = []
        errors: list[dict[str, Any]] = []
        error_rows = duplicates = 0
        labels = {key: label for key, label, _, _ in spec["fields"]}
        for index, source in enumerate(chosen["rows"], start=2):  # row 1 is the header row
            raw = {key: source.get(column) for key, column in chosen_mapping.items()}
            if all(v in (None, "") for v in raw.values()):
                continue
            values, problems, key = self._convert(kind, raw, look) if not missing else ({}, [], ())
            if missing:
                break
            if problems:
                error_rows += 1
                for name, message in problems:
                    if len(errors) < ERROR_LIMIT:
                        errors.append({"row": index, "field": labels.get(name, name),
                                       "message": f"{labels.get(name, name)} {message}"})
                continue
            if key in existing or key in seen:
                duplicates += 1
                continue
            seen.add(key)
            valid.append((index, values))
        if missing:
            errors.append({"row": 1, "field": ", ".join(missing),
                           "message": f"Required columns are not mapped: {', '.join(missing)}"})
        return {"batch": batch, "sheet": chosen["name"], "record_type": kind, "mapping": chosen_mapping,
                "headers": chosen["headers"], "missing_columns": missing, "valid": valid, "errors": errors,
                "error_rows": error_rows, "duplicates": duplicates, "total": len(chosen["rows"])}

    def preview(self, p: Principal, batch_id: str, *, record_type: str | None = None,
                mapping: dict[str, str] | None = None, sheet: str | None = None) -> dict[str, Any]:
        """Validate every row with the chosen mapping and report row-level problems. Nothing is written."""
        self._require_importer(p, "imports.preview")
        check = self._check(p, batch_id, record_type, mapping, sheet)
        spec = SPECS[check["record_type"]]
        return {
            "batch_id": batch_id, "filename": check["batch"]["filename"], "sheet": check["sheet"],
            "record_type": check["record_type"], "record_type_label": spec["label"], "mapping": check["mapping"],
            "headers": check["headers"],
            "fields": [{"key": k, "label": label, "required": required} for k, label, required, _ in spec["fields"]],
            "total_rows": check["total"], "valid_rows": len(check["valid"]), "error_rows": check["error_rows"],
            "duplicate_rows": check["duplicates"], "missing_columns": check["missing_columns"],
            "errors": check["errors"], "sample": [values for _, values in check["valid"][:8]],
            "allowed": p.can(spec["permission"]), "permission": spec["permission"], "note": spec.get("note"),
            "can_import": bool(check["valid"]) and not check["missing_columns"] and p.can(spec["permission"])}

    # ------------------------------------------------------------------ import and undo
    def _write(self, p: Principal, kind: str, values: dict[str, Any], tag: str) -> None:
        core = self.core
        if kind == "invoices":
            core.finance.create_invoice(p, {**values, "status": values["status"]}, source=tag)
        elif kind == "expenses":
            core.finance.create_expense(p, values, source=tag)
        elif kind == "employees":
            core.hr.create_employee(p, values, source=tag)
        elif kind == "suppliers":
            core.procurement.create_supplier(p, values, source=tag)
        elif kind == "customers":
            core.sales.create_customer(p, values, source=tag)
        elif kind == "purchase_orders":
            core.procurement.create_purchase_order(p, {
                "supplier_id": values["supplier_id"], "department_id": values["department_id"],
                "title": values["description"], "notes": values.get("reference") and
                f"External reference {values['reference']}",
                "lines": [{"description": values["description"], "quantity": values["quantity"],
                           "unit_price": values["unit_price"]}]}, source=tag)
        else:
            core.finance.set_budget(p, values, source=tag)

    def commit(self, p: Principal, batch_id: str, *, record_type: str | None = None,
               mapping: dict[str, str] | None = None, sheet: str | None = None) -> dict[str, Any]:
        """Import the valid rows in one transaction. Rows that already exist are skipped."""
        self._require_importer(p, "imports.commit")
        check = self._check(p, batch_id, record_type, mapping, sheet)
        kind = check["record_type"]
        spec = SPECS[kind]
        self.require(p, spec["permission"], action="imports.commit", what=f"import {spec['label'].lower()}")
        if check["missing_columns"]:
            raise Invalid(f"Required columns are not mapped: {', '.join(check['missing_columns'])}.")
        tag = f"import:{batch_id}"
        created = 0
        errors = list(check["errors"])
        error_rows = check["error_rows"]
        with self.db.transaction():
            for row_number, values in check["valid"]:
                try:
                    with self.db.savepoint("import_row"):
                        self._write(p, kind, values, tag)
                    created += 1
                except DomainError as exc:
                    error_rows += 1
                    if len(errors) < ERROR_LIMIT:
                        errors.append({"row": row_number, "field": "", "message": exc.message})
            self.db.update("import_batches", batch_id, {
                "status": "imported", "record_type": kind, "sheet": check["sheet"],
                "mapping": dumps(check["mapping"]), "total_rows": check["total"], "created_count": created,
                "skipped_count": check["duplicates"], "error_count": error_rows, "errors": dumps(errors),
                "committed_at": self.now()})
            self.audit(p, "imports.commit", record_type="import_batch", record_id=batch_id,
                       record_label=check["batch"]["filename"], data_accessed={kind: created},
                       detail=f"Imported {created} {spec['label'].lower()}; {check['duplicates']} already present; "
                              f"{error_rows} rows with errors.")
            self.core.notifications.push(
                p.company_id, p.user_id, kind="import", severity="success" if not error_rows else "warning",
                title=f"Import finished: {created} {spec['label'].lower()} from {check['batch']['filename']}",
                body=f"{check['duplicates']} skipped as already present, {error_rows} rows with errors.",
                link=f"/integrations?import={batch_id}")
            self.emit(p, "import.completed", {"batch_id": batch_id, "record_type": kind, "created": created,
                                              "skipped": check["duplicates"], "errors": error_rows,
                                              "source": tag})
        self._path(batch_id).unlink(missing_ok=True)
        batch = self._batch(p, batch_id)
        batch["can_undo"] = True
        return {"batch": batch, "created": created, "skipped": check["duplicates"], "errors": errors,
                "message": f"Imported {created} {spec['label'].lower()}. {check['duplicates']} rows were already "
                           f"present and were skipped; {error_rows} rows had errors."
                           + (f" {spec['note']}" if spec.get("note") else "")}

    def undo(self, p: Principal, batch_id: str) -> dict[str, Any]:
        """Remove everything an import created, unless later records depend on it."""
        self._require_importer(p, "imports.undo")
        batch = self._batch(p, batch_id)
        if batch["status"] != "imported":
            raise Conflict(f"This import is {batch['status']}; only a completed import can be undone.")
        self.require(p, SPECS[batch["record_type"]]["permission"], action="imports.undo",
                     what=f"undo imports of {SPECS[batch['record_type']]['label'].lower()}")
        tag = f"import:{batch_id}"
        reasons = sources.dependents(self.db, p.company_id, tag)
        if reasons:
            raise Conflict("This import cannot be undone as a whole because " + "; ".join(reasons) + ".")
        requests = int(self.db.scalar("SELECT COUNT(*) FROM approval_requests WHERE company_id = ? AND source = ?",
                                      (p.company_id, tag), 0))
        with self.db.transaction():
            removed = sources.remove(self.db, p.company_id, tag, self.core.settings.files_dir)
            self.db.update("import_batches", batch_id, {"status": "undone", "undone_at": self.now()})
            detail = (f"Removed {sum(removed.values())} records and {requests} approval requests created by the "
                      "import.")
            self.audit(p, "imports.undo", record_type="import_batch", record_id=batch_id,
                       record_label=batch["filename"], data_accessed=removed or None, detail=detail)
        fresh = self._batch(p, batch_id)
        fresh["can_undo"] = False
        return {"batch": fresh, "removed": removed, "approval_requests_removed": requests,
                "message": f"Undone: {sum(removed.values())} records and {requests} approval requests created by "
                           "this import were removed."}
