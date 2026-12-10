"""CSV, XLSX and Markdown rendering for exports and reports."""

from __future__ import annotations

import csv
import io
from typing import Any

Column = tuple[str, str]  # (key, header)


def cell(value: Any) -> Any:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, dict)):
        return str(value)
    return value


def to_csv(rows: list[dict[str, Any]], columns: list[Column]) -> bytes:
    """UTF-8 CSV with a byte-order mark so spreadsheet programs detect the encoding."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([header for _, header in columns])
    for row in rows:
        writer.writerow(["" if row.get(key) is None else cell(row.get(key)) for key, _ in columns])
    return ("﻿" + buffer.getvalue()).encode("utf-8")


def to_xlsx(sheets: list[tuple[str, list[Column], list[dict[str, Any]]]]) -> bytes:
    """A workbook with one sheet per ``(name, columns, rows)``; header row bold, columns sized to content."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    for name, columns, rows in sheets:
        sheet = book.create_sheet(title=(name or "Sheet")[:31])
        sheet.append([header for _, header in columns])
        for item in sheet[1]:
            item.font = Font(bold=True)
        for row in rows:
            sheet.append([cell(row.get(key)) for key, _ in columns])
        for index, (key, header) in enumerate(columns, start=1):
            longest = max([len(str(header))] + [len(str(row.get(key, ""))) for row in rows[:200]])
            sheet.column_dimensions[get_column_letter(index)].width = min(max(10, longest + 2), 60)
        sheet.freeze_panes = "A2"
    if not book.worksheets:
        book.create_sheet("Sheet")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def md_table(columns: list[Column], rows: list[dict[str, Any]], formats: dict[str, str] | None = None) -> str:
    """A Markdown table; ``formats`` maps keys to ``currency``, ``percent`` or ``number``."""
    formats = formats or {}

    def show(key: str, value: Any) -> str:
        if value is None:
            return ""
        kind = formats.get(key)
        if kind == "currency" and isinstance(value, (int, float)):
            return f"EUR {value:,.2f}"
        if kind == "percent" and isinstance(value, (int, float)):
            return f"{value:g}%"
        if isinstance(value, float):
            return f"{value:,.2f}"
        return str(cell(value)).replace("|", "/")

    lines = ["| " + " | ".join(header for _, header in columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(show(key, row.get(key)) for key, _ in columns) + " |")
    return "\n".join(lines)
