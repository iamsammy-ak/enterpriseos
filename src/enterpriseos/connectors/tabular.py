"""Reading tabular data: CSV and XLSX files, and lists of records inside a JSON document."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any

from ..errors import Invalid

MAX_ROWS = 20000
Sheet = dict[str, Any]  # {"name": str, "headers": [str], "rows": [{header: value}]}


def _clean(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time().isoformat() == "00:00:00" else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return value.strip()
    return value


def _sheet(name: str, table: list[list[Any]]) -> Sheet | None:
    """Turn raw rows into a sheet: the first non-empty row is the header row."""
    rows = [row for row in table if any(cell not in (None, "") for cell in row)]
    if not rows:
        return None
    headers = []
    for index, cell in enumerate(rows[0]):
        label = str(cell).strip() if cell not in (None, "") else f"Column {index + 1}"
        while label in headers:
            label += " (2)"
        headers.append(label)
    records = []
    for row in rows[1:MAX_ROWS + 1]:
        padded = list(row) + [None] * (len(headers) - len(row))
        records.append({header: _clean(padded[i]) for i, header in enumerate(headers)})
    return {"name": name, "headers": headers, "rows": records}


def read_csv(content: bytes, name: str = "Sheet1") -> list[Sheet]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    sample = text[:4096]
    delimiter = max((",", ";", "\t", "|"), key=sample.count)
    table = [row for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]
    sheet = _sheet(name, table)
    if sheet is None or not sheet["headers"]:
        raise Invalid("The file has no rows.")
    return [sheet]


def read_xlsx(content: bytes) -> list[Sheet]:
    from openpyxl import load_workbook

    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise Invalid("The file is not a readable Excel workbook (.xlsx).") from exc
    try:
        sheets = []
        for worksheet in book.worksheets:
            table = [list(row) for row in worksheet.iter_rows(values_only=True, max_row=MAX_ROWS + 50)]
            sheet = _sheet(worksheet.title, table)
            if sheet is not None:
                sheets.append(sheet)
    finally:
        book.close()
    if not sheets:
        raise Invalid("The workbook has no sheet with rows.")
    return sheets


def read_json(payload: Any, path: str | None = None) -> list[Sheet]:
    """Records from a JSON document: a list of objects, optionally under a dotted ``path`` such as ``data.items``."""
    node = payload
    for part in [p for p in (path or "").split(".") if p]:
        if not isinstance(node, dict) or part not in node:
            raise Invalid(f"The JSON response has no '{path}' path.")
        node = node[part]
    if isinstance(node, dict):
        lists = [(k, v) for k, v in node.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if len(lists) != 1:
            raise Invalid("The JSON response is not a list of records; give the path to the list (records path).")
        node = lists[0][1]
    if not isinstance(node, list) or not node or not all(isinstance(item, dict) for item in node):
        raise Invalid("The JSON response does not contain a list of records.")
    headers: list[str] = []
    for item in node[:MAX_ROWS]:
        for key in item:
            if key not in headers:
                headers.append(str(key))
    rows = [{h: _clean(item.get(h)) if not isinstance(item.get(h), (dict, list)) else str(item.get(h))
             for h in headers} for item in node[:MAX_ROWS]]
    return [{"name": "records", "headers": headers, "rows": rows}]
