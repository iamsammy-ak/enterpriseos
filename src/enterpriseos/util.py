"""Small shared helpers: ids, money, dates and reporting periods."""

from __future__ import annotations

import calendar
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def new_id(prefix: str) -> str:
    """A random record id such as ``inv_3f9a1c2b7d10``."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def r2(value: float | int | None) -> float:
    """Round money to cents (``None`` counts as zero)."""
    return round(float(value or 0.0) + 0.0, 2)


def fmt_eur(value: float | int | None) -> str:
    """``1234.5`` -> ``EUR 1,234.50`` (whole amounts drop the cents)."""
    amount = r2(value)
    if abs(amount - round(amount)) < 0.005:
        return f"EUR {int(round(amount)):,}"
    return f"EUR {amount:,.2f}"


def fmt_pct(value: float | int | None, digits: int = 1) -> str:
    return f"{float(value or 0.0):.{digits}f}%"


def fmt_date(value: str | date | None) -> str:
    """``2026-11-05`` -> ``5 Nov 2026``."""
    if not value:
        return ""
    d = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    return f"{d.day} {MONTHS[d.month - 1][:3]} {d.year}"


def fold(text: str) -> str:
    """ASCII-fold and lower-case (``Amélie`` -> ``amelie``)."""
    normal = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normal if not unicodedata.combining(ch)).lower()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", fold(text)).strip("_")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: datetime) -> str:
    """ISO-8601 UTC with seconds and a ``Z`` suffix."""
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(value: Any) -> date | None:
    """A date from ISO text, ``dd/mm/yyyy``, ``dd.mm.yyyy``, a ``datetime`` or a ``date``; ``None`` if unreadable."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text[:20].strip(), pattern).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def parse_amount(value: Any) -> float | None:
    """A number from ``1,234.50``, ``1.234,50``, ``EUR 1 234``, ``€450`` and plain numbers; ``None`` if unreadable."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"(?i)eur|€|\s", "", str(value))
    if not text:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        head, _, tail = text.rpartition(",")
        text = head.replace(",", "") + "." + tail if len(tail) in (1, 2) else text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def add_months(d: date, months: int) -> date:
    """Shift by whole months, clamping the day to the target month's length."""
    index = d.year * 12 + (d.month - 1) + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(d.day, calendar.monthrange(year, month + 1)[1]))


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def quarter_of(d: date) -> int:
    return (d.month - 1) // 3 + 1


def quarter_start(year: int, quarter: int) -> date:
    return date(year, 3 * (quarter - 1) + 1, 1)


def quarter_end(year: int, quarter: int) -> date:
    return month_end(date(year, 3 * quarter, 1))


def shift_quarter(year: int, quarter: int, by: int) -> tuple[int, int]:
    index = year * 4 + (quarter - 1) + by
    return index // 4, index % 4 + 1


def working_days(start: date, end: date) -> int:
    """Monday-to-Friday days in ``[start, end]``."""
    if end < start:
        return 0
    return sum(1 for i in range((end - start).days + 1) if (start + timedelta(days=i)).weekday() < 5)


@dataclass(frozen=True)
class Period:
    """A reporting window with the like-for-like window it is compared against."""

    key: str
    label: str
    start: date
    end: date
    prev_start: date
    prev_end: date
    prev_label: str
    to_date: bool = False

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "label": self.label, "start": self.start.isoformat(), "end": self.end.isoformat(),
                "previous_start": self.prev_start.isoformat(), "previous_end": self.prev_end.isoformat(),
                "previous_label": self.prev_label, "to_date": self.to_date}


PERIOD_KEYS = ("this_month", "last_month", "this_quarter", "last_quarter", "ytd", "last_12_months")
_QUARTER_KEY = re.compile(r"^(\d{4})-Q([1-4])$")
_MONTH_KEY = re.compile(r"^(\d{4})-(\d{2})$")
_YEAR_KEY = re.compile(r"^(\d{4})$")
_DAYS_KEY = re.compile(r"^last_(\d{1,3})_days$")
_RANGE_KEY = re.compile(r"^(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})$")


def _span(start: date, end: date) -> str:
    return f"{fmt_date(start)} to {fmt_date(end)}"


def resolve_period(key: str | None, today: date) -> Period:
    """Turn a period key into dates.

    Keys: ``today``, ``this_week``, ``last_week``, ``this_month``, ``last_month``, ``this_quarter``,
    ``last_quarter``, ``ytd`` (alias ``this_year``), ``last_year``, ``last_N_days``, ``last_12_months``, ``all``,
    ``YYYY``, ``YYYY-MM``, ``YYYY-Qn`` and ``YYYY-MM-DD..YYYY-MM-DD``. A period that is still running ends today and
    is compared with the same number of days at the start of the previous period.
    """
    key = (key or "this_quarter").strip()
    if key == "this_year":
        key = "ytd"
    if key == "today":
        return Period(key, fmt_date(today), today, today, today - timedelta(days=1), today - timedelta(days=1),
                      "the day before")
    if key in ("this_week", "last_week"):
        start = today - timedelta(days=today.weekday())
        if key == "last_week":
            start -= timedelta(days=7)
            end = start + timedelta(days=6)
            return Period(key, f"week of {fmt_date(start)}", start, end, start - timedelta(days=7),
                          end - timedelta(days=7), "the week before")
        return Period(key, f"week of {fmt_date(start)}", start, today, start - timedelta(days=7),
                      today - timedelta(days=7), "the same days last week", True)
    if key == "this_month":
        start = month_start(today)
        prev = add_months(start, -1)
        prev_end = min(prev + (today - start), month_end(prev))
        return Period(key, f"{MONTHS[today.month - 1]} {today.year}", start, today, prev, prev_end,
                      f"the same days of {MONTHS[prev.month - 1]}", True)
    if key == "last_month":
        start = add_months(month_start(today), -1)
        prev = add_months(start, -1)
        return Period(key, f"{MONTHS[start.month - 1]} {start.year}", start, month_end(start), prev, month_end(prev),
                      f"{MONTHS[prev.month - 1]} {prev.year}")
    if key == "this_quarter":
        year, q = today.year, quarter_of(today)
        start = quarter_start(year, q)
        py, pq = shift_quarter(year, q, -1)
        prev = quarter_start(py, pq)
        prev_end = min(prev + (today - start), quarter_end(py, pq))
        return Period(key, f"Q{q} {year}", start, today, prev, prev_end, f"the same period of Q{pq} {py}", True)
    if key == "last_quarter":
        year, q = shift_quarter(today.year, quarter_of(today), -1)
        py, pq = shift_quarter(year, q, -1)
        return Period(key, f"Q{q} {year}", quarter_start(year, q), quarter_end(year, q), quarter_start(py, pq),
                      quarter_end(py, pq), f"Q{pq} {py}")
    if key == "ytd":
        start = date(today.year, 1, 1)
        prev = date(today.year - 1, 1, 1)
        return Period(key, f"{today.year} to date", start, today, prev, prev + (today - start),
                      f"the same period of {today.year - 1}", True)
    if key == "last_year":
        year = today.year - 1
        return Period(key, str(year), date(year, 1, 1), date(year, 12, 31), date(year - 1, 1, 1),
                      date(year - 1, 12, 31), str(year - 1))
    if key == "last_12_months":
        start = today - timedelta(days=364)
        return Period(key, "last 12 months", start, today, start - timedelta(days=365), start - timedelta(days=1),
                      "the 12 months before")
    if key == "all":
        return Period(key, "all time", date(2000, 1, 1), today, date(1990, 1, 1), date(1999, 12, 31), "earlier")
    match = _DAYS_KEY.match(key)
    if match:
        n = max(1, int(match.group(1)))
        start = today - timedelta(days=n - 1)
        return Period(key, f"last {n} days", start, today, start - timedelta(days=n), start - timedelta(days=1),
                      f"the {n} days before")
    match = _QUARTER_KEY.match(key)
    if match:
        year, q = int(match.group(1)), int(match.group(2))
        py, pq = shift_quarter(year, q, -1)
        start, end = quarter_start(year, q), quarter_end(year, q)
        if start <= today <= end:
            prev = quarter_start(py, pq)
            return Period(key, f"Q{q} {year}", start, today, prev, min(prev + (today - start), quarter_end(py, pq)),
                          f"the same period of Q{pq} {py}", True)
        return Period(key, f"Q{q} {year}", start, end, quarter_start(py, pq), quarter_end(py, pq), f"Q{pq} {py}")
    match = _MONTH_KEY.match(key)
    if match and 1 <= int(match.group(2)) <= 12:
        start = date(int(match.group(1)), int(match.group(2)), 1)
        prev = add_months(start, -1)
        if start <= today <= month_end(start):
            return Period(key, f"{MONTHS[start.month - 1]} {start.year}", start, today, prev,
                          min(prev + (today - start), month_end(prev)), f"the same days of {MONTHS[prev.month - 1]}",
                          True)
        return Period(key, f"{MONTHS[start.month - 1]} {start.year}", start, month_end(start), prev, month_end(prev),
                      f"{MONTHS[prev.month - 1]} {prev.year}")
    match = _YEAR_KEY.match(key)
    if match:
        year = int(match.group(1))
        end = today if year == today.year else date(year, 12, 31)
        return Period(key, str(year), date(year, 1, 1), end, date(year - 1, 1, 1),
                      date(year - 1, 1, 1) + (end - date(year, 1, 1)), str(year - 1), year == today.year)
    match = _RANGE_KEY.match(key)
    if match:
        start, end = date.fromisoformat(match.group(1)), date.fromisoformat(match.group(2))
        if end < start:
            start, end = end, start
        length = (end - start).days + 1
        return Period(key, _span(start, end), start, end, start - timedelta(days=length), start - timedelta(days=1),
                      "the period before")
    raise ValueError(f"Unknown period '{key}'.")


def pct_change(current: float, previous: float) -> float | None:
    """Percentage change, or ``None`` when there is no base to compare with."""
    if not previous:
        return None
    return round((current - previous) / abs(previous) * 100.0, 1)
