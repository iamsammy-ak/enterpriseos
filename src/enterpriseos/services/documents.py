"""Documents: upload, text extraction, rule-based classification, linking and access by classification.

Files are stored under the data folder by generated id, never under a user-supplied path. Access:

* ``public``: everyone in the company;
* ``internal``: the owning department, and every manager-level role;
* ``confidential``: the manager of the owning department and the executive;
* ``restricted``: only the manager of the owning department.

The uploader can always read their own upload. ``documents.manage`` (administrator) can see and change metadata of
every document but does not gain the right to read confidential or restricted text.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

from ..config import UPLOAD_EXTENSIONS
from ..errors import Invalid, NotFound, TooLarge
from ..permissions import Principal
from ..services.approvals import MANAGER_ROLES
from ..util import new_id, parse_amount, parse_date
from .base import Service, like

CLASSIFICATIONS = ("public", "internal", "confidential", "restricted")
DOC_TYPES = ("invoice", "quotation", "contract", "policy", "report", "data", "other")
LINK_TYPES = ("invoice", "purchase_order", "supplier", "customer", "project", "employee", "quotation", "expense")
MAX_TEXT = 200_000
_TYPE_RULES = [
    ("invoice", ("invoice number", "invoice date", "vat", "amount due", "total due", "fattura", "rechnung")),
    ("quotation", ("quotation", "quote", "valid until", "offer")),
    ("contract", ("agreement", "contract", "hereby", "term:", "parties")),
    ("policy", ("policy", "procedure", "guideline", "handbook")),
    ("report", ("report", "summary", "review", "minutes", "status")),
]
_MONEY = r"(?:EUR|€)?\s*([0-9][0-9.,' ]*[0-9]|[0-9])\s*(?:EUR|€)?"


def extract_text(path: Path, ext: str) -> str:
    """Plain text of an uploaded file (best effort; an unreadable file yields an empty string)."""
    try:
        if ext in (".txt", ".md", ".csv", ".json"):
            return path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT]
        if ext == ".pdf":
            import pypdfium2

            pdf = pypdfium2.PdfDocument(str(path))
            try:
                pages = []
                for index in range(min(len(pdf), 40)):
                    page = pdf[index]
                    text_page = page.get_textpage()
                    pages.append(text_page.get_text_range())
                    text_page.close()
                    page.close()
                return "\n".join(pages)[:MAX_TEXT]
            finally:
                pdf.close()
        if ext == ".docx":
            import docx

            document = docx.Document(str(path))
            parts = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            return "\n".join(parts)[:MAX_TEXT]
        if ext == ".xlsx":
            import openpyxl

            book = openpyxl.load_workbook(io.BytesIO(path.read_bytes()), read_only=True, data_only=True)
            try:
                lines = []
                for sheet in book.worksheets[:5]:
                    lines.append(f"# {sheet.title}")
                    for i, row in enumerate(sheet.iter_rows(values_only=True)):
                        if i >= 200:
                            break
                        lines.append(" | ".join("" if cell is None else str(cell) for cell in row))
                return "\n".join(lines)[:MAX_TEXT]
            finally:
                book.close()
    except Exception:
        return ""
    return ""


def classify(text: str, filename: str) -> str:
    """Document type from keyword rules over the text and the file name."""
    haystack = f"{filename}\n{text[:4000]}".lower()
    best, best_hits = "other", 0
    for doc_type, words in _TYPE_RULES:
        hits = sum(1 for word in words if word in haystack)
        if hits > best_hits:
            best, best_hits = doc_type, hits
    return best


def extract_invoice_fields(text: str, supplier_names: list[str]) -> dict[str, Any]:
    """Rule-based extraction of supplier, number, dates and amounts from invoice-like text.

    Returns only what the rules found; ``missing`` lists required fields that were not found, so the reviewer sees
    exactly what still has to be entered.
    """
    out: dict[str, Any] = {}
    lowered = text.lower()
    for name in sorted(supplier_names, key=len, reverse=True):
        if name.lower() in lowered:
            out["supplier"] = name
            break
    if "supplier" not in out:
        match = re.search(r"(?im)^\s*(?:supplier|from|vendor)\s*[:\-]\s*(.+)$", text)
        if match:
            out["supplier"] = match.group(1).strip()[:120]
    match = re.search(r"(?im)invoice\s*(?:number|no\.?|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,30})", text)
    if match:
        out["number"] = match.group(1).strip()
    for key, pattern in (("issue_date", r"(?im)(?:invoice\s*date|date\s*of\s*issue|issued)\s*[:\-]?\s*([0-9]{1,4}"
                                        r"[./\-][0-9]{1,2}[./\-][0-9]{1,4})"),
                         ("due_date", r"(?im)(?:due\s*date|payment\s*due|due)\s*[:\-]?\s*([0-9]{1,4}[./\-][0-9]{1,2}"
                                      r"[./\-][0-9]{1,4})")):
        match = re.search(pattern, text)
        parsed = parse_date(match.group(1)) if match else None
        if parsed:
            out[key] = parsed.isoformat()
    for key, pattern in (("net", r"(?im)(?:net\s*amount|net|subtotal)\s*[:\-]?\s*" + _MONEY),
                         ("vat", r"(?im)(?:vat|tax)(?:\s*[0-9.,]+\s*%)?\s*[:\-]?\s*" + _MONEY),
                         ("total", r"(?im)(?:^|\s)(?:total(?:\s*due)?|amount\s*due|grand\s*total)\s*[:\-]?\s*"
                                   + _MONEY)):
        match = re.search(pattern, text)
        value = parse_amount(match.group(1)) if match else None
        if value is not None:
            out[key] = round(value, 2)
    match = re.search(r"(?im)^\s*description\s*[:\-]\s*(.+)$", text)
    if match:
        out["description"] = match.group(1).strip()[:200]
    if "net" not in out and "total" in out and "vat" in out:
        out["net"] = round(out["total"] - out["vat"], 2)
    out["missing"] = [key for key in ("supplier", "number", "issue_date", "total") if key not in out]
    return out


class DocumentService(Service):
    module = "documents"

    # ------------------------------------------------------------------ access
    def can_read(self, p: Principal, doc: dict[str, Any]) -> bool:
        if doc.get("owner_id") and doc["owner_id"] == p.employee_id:
            return True
        level = doc["classification"]
        same = bool(p.department_id) and doc.get("department_id") == p.department_id
        manager_of_dept = same and p.role in MANAGER_ROLES
        if level == "public":
            return True
        if level == "internal":
            return same or p.role != "employee"
        if level == "confidential":
            return manager_of_dept or p.role == "executive"
        return manager_of_dept

    def _row(self, company_id: str, document_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT x.*, d.name AS department, o.name AS owner FROM documents x LEFT JOIN departments d "
            "ON d.id = x.department_id LEFT JOIN employees o ON o.id = x.owner_id WHERE x.id = ? "
            "AND x.company_id = ?", (document_id, company_id))
        if row is None:
            raise NotFound("Document")
        return row

    def _public(self, p: Principal, row: dict[str, Any], *, with_text: bool = False) -> dict[str, Any]:
        readable = self.can_read(p, row)
        doc = {k: row[k] for k in ("id", "title", "filename", "ext", "size", "doc_type", "department_id",
                                   "department", "classification", "owner_id", "owner", "linked_type", "linked_id",
                                   "source", "created_at")}
        doc["readable"] = readable
        doc["simulated"] = str(row.get("source") or "").startswith("simulated:")
        doc["extracted"] = json.loads(row["extracted"]) if readable and row.get("extracted") else None
        if with_text:
            doc["text"] = row["text"] if readable else None
        return doc

    # ------------------------------------------------------------------ reading
    def list(self, p: Principal, *, q: str | None = None, doc_type: str | None = None,
             department_id: str | None = None, classification: str | None = None, linked_type: str | None = None,
             linked_id: str | None = None, sort: str | None = None, order: str | None = None, page: int = 1,
             page_size: int = 50) -> dict[str, Any]:
        """Documents the caller may read (administrators also see metadata of the rest, flagged unreadable)."""
        self.require(p, "documents.read", action="documents.read", what="see documents")
        where = ["x.company_id = ?"]
        params: list[Any] = [p.company_id]
        for clause, value in (("x.doc_type = ?", doc_type), ("x.department_id = ?", department_id),
                              ("x.classification = ?", classification), ("x.linked_type = ?", linked_type),
                              ("x.linked_id = ?", linked_id)):
            if value:
                where.append(clause)
                params.append(value)
        rows = self.db.all(
            "SELECT x.*, d.name AS department, o.name AS owner FROM documents x LEFT JOIN departments d "
            "ON d.id = x.department_id LEFT JOIN employees o ON o.id = x.owner_id WHERE " + " AND ".join(where),
            params)
        manage = p.can("documents.manage")
        visible = [r for r in rows if manage or self.can_read(p, r)]
        if q:
            needle = q.lower()
            visible = [r for r in visible if needle in r["title"].lower() or needle in r["filename"].lower()
                       or (self.can_read(p, r) and needle in r["text"].lower())]
        keys = {"created_at": "created_at", "title": "title", "doc_type": "doc_type", "size": "size",
                "classification": "classification"}
        if sort and sort not in keys:
            raise Invalid(f"Cannot sort by '{sort}'. Allowed: {', '.join(sorted(keys))}.")
        key = keys[sort or "created_at"]
        visible.sort(key=lambda r: (r[key] is None, r[key]), reverse=(order or "desc").lower() == "desc")
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 50), 500))
        items = []
        for row in visible[(page - 1) * page_size: page * page_size]:
            doc = self._public(p, row)
            if q and doc["readable"]:
                doc["snippet"] = self._snippet(row["text"], q)
            items.append(doc)
        return {"items": items, "total": len(visible), "page": page, "page_size": page_size}

    @staticmethod
    def _snippet(text: str, q: str, width: int = 160) -> str | None:
        index = text.lower().find(q.lower())
        if index < 0:
            return None
        start = max(0, index - width // 3)
        return ("..." if start else "") + " ".join(text[start:start + width].split()) + "..."

    def get(self, p: Principal, document_id: str) -> dict[str, Any]:
        """Metadata plus the extracted text (the preview). Refused when the classification does not allow it."""
        self.require(p, "documents.read", action="documents.read", what="see documents")
        row = self._row(p.company_id, document_id)
        if not self.can_read(p, row):
            if p.can("documents.manage"):
                return self._public(p, row, with_text=True)
            raise self.deny(p, "documents.read",
                            f"This document is classified {row['classification']} and is not available to you.",
                            action="documents.read", record_type="document", record_id=row["id"])
        return self._public(p, row, with_text=True)

    def file_path(self, p: Principal, document_id: str) -> tuple[Path, dict[str, Any]]:
        row = self._row(p.company_id, document_id)
        if not self.can_read(p, row):
            raise self.deny(p, "documents.read",
                            f"This document is classified {row['classification']} and is not available to you.",
                            action="documents.download", record_type="document", record_id=row["id"])
        path = self.core.settings.files_dir / f"{row['id']}{row['ext']}"
        if not path.is_file():
            raise NotFound("Document file")
        self.audit(p, "documents.download", record_type="document", record_id=row["id"], record_label=row["title"])
        return path, row

    # ------------------------------------------------------------------ writing
    def upload(self, p: Principal, filename: str, content: bytes, *, title: str | None = None,
               doc_type: str | None = None, department_id: str | None = None, classification: str | None = None,
               linked_type: str | None = None, linked_id: str | None = None,
               source: str | None = None) -> dict[str, Any]:
        """Store an uploaded file, extract its text and classify it."""
        self.require(p, "documents.read", "automation.intake", action="documents.upload", what="upload documents")
        name = Path(filename or "upload").name
        ext = Path(name).suffix.lower()
        if ext not in UPLOAD_EXTENSIONS:
            raise Invalid(f"Files of type '{ext or 'unknown'}' are not accepted. Allowed: "
                          f"{', '.join(UPLOAD_EXTENSIONS)}.")
        if len(content) > self.core.settings.max_upload_bytes:
            raise TooLarge(f"The file is larger than {self.core.settings.max_upload_mb} MB.")
        if not content:
            raise Invalid("The file is empty.")
        if classification and classification not in CLASSIFICATIONS:
            raise Invalid(f"classification must be one of: {', '.join(CLASSIFICATIONS)}.")
        if doc_type and doc_type not in DOC_TYPES:
            raise Invalid(f"doc_type must be one of: {', '.join(DOC_TYPES)}.")
        if linked_type and linked_type not in LINK_TYPES:
            raise Invalid(f"linked_type must be one of: {', '.join(LINK_TYPES)}.")
        department_id = department_id or p.department_id
        if department_id and not self.department_name(department_id):
            raise Invalid("Unknown department.")
        doc_id = new_id("doc")
        path = self.core.settings.files_dir / f"{doc_id}{ext}"
        path.write_bytes(content)
        text = extract_text(path, ext)
        kind = doc_type or ("data" if ext in (".csv", ".xlsx", ".json") else classify(text, name))
        extracted = None
        if kind == "invoice":
            suppliers = [r["name"] for r in self.db.all("SELECT name FROM suppliers WHERE company_id = ?",
                                                        (p.company_id,))]
            extracted = extract_invoice_fields(text, suppliers)
        with self.db.transaction():
            self.db.insert("documents", {
                "id": doc_id, "company_id": p.company_id, "title": (title or Path(name).stem)[:200],
                "filename": name[:200], "ext": ext, "size": len(content), "doc_type": kind,
                "department_id": department_id, "classification": classification or "internal",
                "owner_id": p.employee_id, "linked_type": linked_type, "linked_id": linked_id, "text": text,
                "extracted": json.dumps(extracted) if extracted else None, "source": self.source_of(p, source),
                "created_at": self.now()})
            self.audit(p, "documents.upload", record_type="document", record_id=doc_id, record_label=name[:120],
                       detail=f"{kind}, {len(content)} bytes, classified {classification or 'internal'}")
        return self._public(p, self._row(p.company_id, doc_id), with_text=True)

    def _may_change(self, p: Principal, row: dict[str, Any]) -> bool:
        owner = row.get("owner_id") and row["owner_id"] == p.employee_id
        manager = p.role in MANAGER_ROLES and bool(p.department_id) and row["department_id"] == p.department_id
        return bool(owner or manager or p.can("documents.manage"))

    def update(self, p: Principal, document_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Change title, type, classification, department or the linked record."""
        with self.db.transaction():
            row = self._row(p.company_id, document_id)
            if not self._may_change(p, row):
                raise self.deny(p, "documents.manage", "You are not allowed to change this document.",
                                action="documents.update", record_type="document", record_id=row["id"])
            updates: dict[str, Any] = {}
            for key, allowed in (("classification", CLASSIFICATIONS), ("doc_type", DOC_TYPES)):
                if changes.get(key) is not None:
                    if changes[key] not in allowed:
                        raise Invalid(f"{key} must be one of: {', '.join(allowed)}.")
                    updates[key] = changes[key]
            if changes.get("title") is not None:
                updates["title"] = str(changes["title"])[:200]
            if changes.get("department_id") is not None:
                if not self.department_name(changes["department_id"]):
                    raise Invalid("Unknown department.")
                updates["department_id"] = changes["department_id"]
            if "linked_type" in changes or "linked_id" in changes:
                if changes.get("linked_type") and changes["linked_type"] not in LINK_TYPES:
                    raise Invalid(f"linked_type must be one of: {', '.join(LINK_TYPES)}.")
                updates["linked_type"] = changes.get("linked_type")
                updates["linked_id"] = changes.get("linked_id") if changes.get("linked_type") else None
            if not updates:
                raise Invalid("Nothing to update.")
            self.db.update("documents", row["id"], updates)
            self.audit(p, "documents.update", record_type="document", record_id=row["id"], record_label=row["title"],
                       detail=f"Changed: {', '.join(sorted(updates))}")
        return self._public(p, self._row(p.company_id, row["id"]), with_text=True)

    def delete(self, p: Principal, document_id: str) -> dict[str, Any]:
        with self.db.transaction():
            row = self._row(p.company_id, document_id)
            if not self._may_change(p, row):
                raise self.deny(p, "documents.manage", "You are not allowed to delete this document.",
                                action="documents.delete", record_type="document", record_id=row["id"])
            self.db.execute("DELETE FROM documents WHERE id = ?", (row["id"],))
            self.audit(p, "documents.delete", record_type="document", record_id=row["id"], record_label=row["title"])
        (self.core.settings.files_dir / f"{row['id']}{row['ext']}").unlink(missing_ok=True)
        return {"deleted": True, "id": row["id"]}

    def search_ids(self, p: Principal, q: str, limit: int = 8) -> list[dict[str, Any]]:
        """Readable documents whose title or text contains ``q`` (for global search)."""
        rows = self.db.all(
            "SELECT x.*, d.name AS department, o.name AS owner FROM documents x LEFT JOIN departments d "
            "ON d.id = x.department_id LEFT JOIN employees o ON o.id = x.owner_id WHERE x.company_id = ? "
            "AND (x.title LIKE ? ESCAPE '\\' OR x.text LIKE ? ESCAPE '\\') ORDER BY x.created_at DESC",
            (p.company_id, like(q), like(q)))
        return [self._public(p, r) for r in rows if self.can_read(p, r)][:limit]
