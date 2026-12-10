"""Entity extraction for the deterministic recogniser: periods, dates, amounts, quantities and named records.

Names are resolved against directory-level data only (employee, supplier, customer, project, department and
catalogue names). Finding a name says nothing about what the caller may read: the tools enforce that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import get_close_matches
from typing import Any

from ..store.db import Database
from ..util import MONTHS, fold, quarter_of

NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
                "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100, "dozen": 12, "couple": 2}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTH_INDEX = {name.lower(): i + 1 for i, name in enumerate(MONTHS)}
MONTH_INDEX.update({name.lower()[:3]: i + 1 for i, name in enumerate(MONTHS)})
MONTH_INDEX["sept"] = 9
_MONTH = "|".join(sorted(MONTH_INDEX, key=len, reverse=True))
RECORD_KINDS = {"INV": "invoice", "BILL": "invoice", "PO": "purchase_order", "PR": "purchase_requisition",
                "APR": "approval", "EXP": "expense", "LV": "leave_request", "QUO": "quotation", "DEL": "delivery"}
_RECORD = re.compile(r"\b(INV|BILL|PO|PR|APR|EXP|LV|QUO|DEL)[- ]?(\d{4})[- ](\d{3,5})\b", re.IGNORECASE)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?\s+({_MONTH})\b(?:\s+(\d{{4}}))?")
_MONTH_DAY = re.compile(rf"\b({_MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?")
_DAY_RANGE = re.compile(rf"\b(\d{{1,2}})\s*(?:-|to|until|through)\s*(\d{{1,2}})\s+({_MONTH})\b(?:\s+(\d{{4}}))?")
_AMOUNT = re.compile(r"(?:(?:eur|€)\s*([0-9][0-9.,]*)\s*(k|m)?\b)|"
                     r"(?:\b([0-9][0-9.,]*)\s*(k|m)?\s*(?:eur\b|euros?\b|€))")
_NUMBER = re.compile(r"(?<![\w.-])(\d+(?:[.,]\d+)?)(?![\w-])")
_QUARTER = re.compile(r"\bq([1-4])(?:\s+(\d{4}))?\b")
_LAST_DAYS = re.compile(r"\b(?:last|past|previous)\s+(\d{1,3})\s+days\b")
_FOR_DAYS = re.compile(r"\bfor\s+(\d{1,2}|a|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:working\s+)?days?\b")
_QUOTED = re.compile(r"[\"“']([^\"”']{2,200})[\"”']")

PERIOD_PHRASES: list[tuple[str, str]] = [
    ("year to date", "ytd"), ("this year", "ytd"), ("current year", "ytd"), ("ytd", "ytd"), ("last year", "last_year"),
    ("previous year", "last_year"), ("last 12 months", "last_12_months"), ("past 12 months", "last_12_months"),
    ("last twelve months", "last_12_months"), ("past year", "last_12_months"),
    ("this quarter", "this_quarter"), ("current quarter", "this_quarter"), ("quarter to date", "this_quarter"),
    ("last quarter", "last_quarter"), ("previous quarter", "last_quarter"), ("prior quarter", "last_quarter"),
    ("this month", "this_month"), ("current month", "this_month"), ("month to date", "this_month"),
    ("last month", "last_month"), ("previous month", "last_month"), ("prior month", "last_month"),
    ("this week", "this_week"), ("current week", "this_week"), ("last week", "last_week"),
    ("previous week", "last_week"), ("today", "today"),
]
WEAK_PERIODS = [("quarterly", "this_quarter"), ("monthly", "this_month"), ("weekly", "this_week"),
                ("annual", "ytd"), ("yearly", "ytd")]


def normalise(text: str) -> str:
    """Lower-case, ASCII-folded text with punctuation that carries no meaning removed."""
    out = fold(text).replace("’", "'")
    out = re.sub(r"[^\w\s%€./,'&:+-]", " ", out)
    return re.sub(r"\s+", " ", out).strip()


def stem(word: str) -> str:
    """Very light stemming: plurals and the commonest verb endings."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "shes", "ches", "xes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


@dataclass
class Entities:
    text: str
    norm: str
    period: str | None = None
    period_strength: str = "none"  # none | weak (an adjective such as "quarterly") | explicit
    dates: list[date] = field(default_factory=list)
    days: int | None = None
    amounts: list[float] = field(default_factory=list)
    numbers: list[float] = field(default_factory=list)
    item_quantities: list[tuple[dict[str, Any], float | None]] = field(default_factory=list)
    departments: list[dict[str, Any]] = field(default_factory=list)
    employees: list[dict[str, Any]] = field(default_factory=list)
    suppliers: list[dict[str, Any]] = field(default_factory=list)
    customers: list[dict[str, Any]] = field(default_factory=list)
    projects: list[dict[str, Any]] = field(default_factory=list)
    records: list[tuple[str, str]] = field(default_factory=list)  # (kind, number)
    quoted: list[str] = field(default_factory=list)
    top_n: int | None = None
    #: Files attached to the message: ``{"kind": "table" | "document", "batch_id" | "document_id": ...}``.
    attachments: list[dict[str, Any]] = field(default_factory=list)

    def first(self, kind: str) -> dict[str, Any] | None:
        values = getattr(self, kind)
        return values[0] if values else None

    def record(self, *kinds: str) -> str | None:
        for kind, number in self.records:
            if not kinds or kind in kinds:
                return number
        return None

    def summary(self) -> list[str]:
        """Human-readable list of what was recognised (shown in the context-retrieval stage)."""
        parts: list[str] = []
        if self.period:
            parts.append(f"period: {self.period.replace('_', ' ')}")
        for label, values in (("department", self.departments), ("employee", self.employees),
                              ("supplier", self.suppliers), ("customer", self.customers),
                              ("project", self.projects)):
            parts += [f"{label}: {v['name']}" for v in values]
        for item, quantity in self.item_quantities:
            parts.append(f"item: {item['name']}" + (f" x {quantity:g}" if quantity else ""))
        parts += [f"{kind.replace('_', ' ')}: {number}" for kind, number in self.records]
        parts += [f"amount: EUR {a:,.2f}" for a in self.amounts]
        parts += [f"date: {d.isoformat()}" for d in self.dates]
        return parts


class Lexicon:
    """Names that can be recognised in a request, loaded per company (directory-level data only)."""

    def __init__(self, db: Database, company_id: str) -> None:
        self.departments = db.all("SELECT id, name FROM departments WHERE company_id = ?", (company_id,))
        self.employees = db.all("SELECT id, name, first_name, last_name FROM employees WHERE company_id = ? "
                                "AND status = 'active'", (company_id,))
        self.suppliers = db.all("SELECT id, name FROM suppliers WHERE company_id = ?", (company_id,))
        self.customers = db.all("SELECT id, name FROM customers WHERE company_id = ?", (company_id,))
        self.projects = db.all("SELECT id, name, code FROM projects WHERE company_id = ?", (company_id,))
        self.items = db.all("SELECT id, name, keywords, typical_price, unit FROM catalog_items WHERE company_id = ?",
                            (company_id,))
        self._firsts: dict[str, int] = {}
        self._lasts: dict[str, int] = {}
        for person in self.employees:
            for bucket, key in ((self._firsts, "first_name"), (self._lasts, "last_name")):
                name = fold(person[key])
                bucket[name] = bucket.get(name, 0) + 1
        self.item_words: dict[str, dict[str, Any]] = {}
        for item in self.items:
            for word in item["keywords"].lower().split():
                self.item_words.setdefault(word, item)

    @staticmethod
    def _keys(name: str, drop: tuple[str, ...]) -> list[str]:
        """Phrases that identify a company name: the full name and its distinctive leading words."""
        full = fold(name)
        words = [w for w in re.findall(r"[a-z0-9]+", full) if w not in drop]
        keys = [full, " ".join(words)]
        if words:
            keys.append(" ".join(words[:2]) if len(words) > 1 else words[0])
            if len(words[0]) >= 5:
                keys.append(words[0])
        return [k for k in dict.fromkeys(keys) if len(k) >= 4]

    def people(self, norm: str, tokens: list[str]) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for person in self.employees:
            if fold(person["name"]) in norm:
                found.append(person)
        if found:
            return found
        words = set(tokens)
        for person in self.employees:
            first, last = fold(person["first_name"]), fold(person["last_name"])
            if (last in words and self._lasts.get(last) == 1 and len(last) >= 4) or (
                    first in words and self._firsts.get(first) == 1 and len(first) >= 4
                    and first not in ("will", "mark", "may")):
                found.append(person)
        return found

    def companies(self, rows: list[dict[str, Any]], norm: str, tokens: list[str]) -> list[dict[str, Any]]:
        drop = ("ag", "gmbh", "srl", "s.r.l", "spa", "bv", "ltd", "lda", "ou", "oy", "as", "ab", "sarl", "sp", "z",
                "o", "the", "group", "s", "r", "l", "p", "a", "b", "v")
        found: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            for key in self._keys(row["name"], drop):
                position = norm.find(key)
                if position < 0 and " " not in key:
                    close = get_close_matches(key, [t for t in tokens if abs(len(t) - len(key)) <= 1], 1, 0.86)
                    position = norm.find(close[0]) if close else -1
                if position >= 0:
                    found.append((position, row))
                    break
        return [row for _, row in sorted(found, key=lambda x: x[0])]

    def named(self, rows: list[dict[str, Any]], norm: str, extra: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        found = []
        for row in rows:
            names = [fold(row["name"])] + [fold(str(row[k])) for k in extra if row.get(k)]
            short = fold(row["name"]).replace("project ", "")
            if any(n in norm for n in names) or (len(short) >= 5 and re.search(rf"\b{re.escape(short)}\b", norm)):
                found.append(row)
        return found


def _year_for(month: int, day: int, year: str | None, today: date, future: bool) -> date | None:
    try:
        if year:
            return date(int(year), month, day)
        candidate = date(today.year, month, day)
    except ValueError:
        return None
    if future and candidate < today - timedelta(days=3):
        return date(today.year + 1, month, day)
    return candidate


def extract_dates(norm: str, today: date, *, future: bool = True) -> list[date]:
    """Explicit dates in reading order (ranges such as ``3-7 March`` yield both ends)."""
    found: list[tuple[int, date]] = []
    taken: list[tuple[int, int]] = []

    def free(span: tuple[int, int]) -> bool:
        return all(span[1] <= a or span[0] >= b for a, b in taken)

    for match in _DAY_RANGE.finditer(norm):
        month = MONTH_INDEX[match.group(3)]
        for group in (1, 2):
            parsed = _year_for(month, int(match.group(group)), match.group(4), today, future)
            if parsed:
                found.append((match.start() + group, parsed))
        taken.append(match.span())
    for pattern, order in ((_ISO, "ymd"), (_DMY, "dmy")):
        for match in pattern.finditer(norm):
            if not free(match.span()):
                continue
            a, b, c = (int(g) for g in match.groups())
            try:
                found.append((match.start(), date(a, b, c) if order == "ymd" else date(c, b, a)))
                taken.append(match.span())
            except ValueError:
                continue
    for pattern, day_group, month_group in ((_DAY_MONTH, 1, 2), (_MONTH_DAY, 2, 1)):
        for match in pattern.finditer(norm):
            if not free(match.span()):
                continue
            parsed = _year_for(MONTH_INDEX[match.group(month_group)], int(match.group(day_group)), match.group(3),
                               today, future)
            if parsed:
                found.append((match.start(), parsed))
                taken.append(match.span())
    for word, offset in (("day after tomorrow", 2), ("tomorrow", 1), ("yesterday", -1)):
        position = norm.find(word)
        if position >= 0 and free((position, position + len(word))):
            found.append((position, today + timedelta(days=offset)))
            taken.append((position, position + len(word)))
    for match in re.finditer(r"\b(next|this|on)?\s*(" + "|".join(WEEKDAYS) + r")\b", norm):
        if not free(match.span()):
            continue
        ahead = (WEEKDAYS.index(match.group(2)) - today.weekday()) % 7
        ahead = ahead or 7
        if match.group(1) == "next" and ahead < 7 - today.weekday():
            ahead += 7
        found.append((match.start(), today + timedelta(days=ahead)))
    if "next week" in norm and not found:
        monday = today + timedelta(days=7 - today.weekday())
        found += [(norm.find("next week"), monday), (norm.find("next week") + 1, monday + timedelta(days=4))]
    return [d for _, d in sorted(found, key=lambda x: x[0])]


def extract_period(norm: str, today: date) -> tuple[str | None, str]:
    for phrase, key in PERIOD_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", norm):
            return key, "explicit"
    match = _LAST_DAYS.search(norm)
    if match:
        return f"last_{int(match.group(1))}_days", "explicit"
    match = _QUARTER.search(norm)
    if match:
        year = int(match.group(2)) if match.group(2) else today.year
        return f"{year}-Q{match.group(1)}", "explicit"
    match = re.search(rf"\b(?:in|for|during|of)\s+({_MONTH})\b(?:\s+(\d{{4}}))?", norm)
    if match and not re.search(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{match.group(1)}\b", norm):
        month = MONTH_INDEX[match.group(1)]
        year = int(match.group(2)) if match.group(2) else (today.year if month <= today.month else today.year - 1)
        return f"{year}-{month:02d}", "explicit"
    match = re.search(r"\b(?:in|for|during)\s+(20\d{2})\b", norm)
    if match:
        return match.group(1), "explicit"
    for word, key in WEAK_PERIODS:
        if re.search(rf"\b{word}\b", norm):
            return key, "weak"
    return None, "none"


def _number(text: str) -> float | None:
    cleaned = text.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text) else text.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def extract(text: str, lexicon: Lexicon, today: date) -> Entities:
    """Everything the recogniser can pull out of one request."""
    norm = normalise(text)
    tokens = re.findall(r"[a-z0-9]+", norm)
    entities = Entities(text=text, norm=norm)
    entities.quoted = [m.group(1).strip() for m in _QUOTED.finditer(text)]
    for match in _RECORD.finditer(text):
        prefix = match.group(1).upper()
        entities.records.append((RECORD_KINDS[prefix], f"{prefix}-{match.group(2)}-{match.group(3)}"))
    entities.period, entities.period_strength = extract_period(norm, today)
    entities.dates = extract_dates(norm, today)
    match = _FOR_DAYS.search(norm)
    if match:
        word = match.group(1)
        entities.days = int(word) if word.isdigit() else NUMBER_WORDS.get(word)
    scrubbed = _RECORD.sub(" ", norm)
    for match in _AMOUNT.finditer(scrubbed):
        raw, scale = (match.group(1), match.group(2)) if match.group(1) else (match.group(3), match.group(4))
        value = _number(raw.rstrip(".,"))
        if value is not None:
            entities.amounts.append(value * {"k": 1000, "m": 1_000_000}.get(scale or "", 1))
    scrubbed = _AMOUNT.sub(" ", scrubbed)
    scrubbed = _ISO.sub(" ", _DMY.sub(" ", scrubbed))
    for match in _NUMBER.finditer(scrubbed):
        value = _number(match.group(1))
        if value is not None:
            entities.numbers.append(value)
    # "20 monitors", "ten laptops", "a docking station"
    words = scrubbed.split()
    seen_items: set[str] = set()
    for index, word in enumerate(words):
        item = lexicon.item_words.get(word.strip(".,")) or lexicon.item_words.get(stem(word.strip(".,")))
        if item is None or item["id"] in seen_items:
            continue
        seen_items.add(item["id"])
        quantity: float | None = None
        for back in range(1, 5):
            if index - back < 0:
                break
            previous = words[index - back].strip(".,")
            if re.fullmatch(r"\d+(?:[.,]\d+)?", previous):
                quantity = _number(previous)
                break
            if previous in NUMBER_WORDS and previous not in ("a", "an"):
                quantity = float(NUMBER_WORDS[previous])
                break
        entities.item_quantities.append((item, quantity))
    match = re.search(r"\b(?:top|latest|last|first|best|recent)\s+(\d{1,2}|two|three|four|five|six|ten)\b", norm) or \
        re.search(r"\b(\d{1,2}|two|three|four|five|six|ten)\s+(?:latest|most recent|newest|last|biggest|largest|top)\b",
                  norm)
    if match:
        word = match.group(1)
        entities.top_n = int(word) if word.isdigit() else NUMBER_WORDS.get(word)
    for department in lexicon.departments:
        name = fold(department["name"])
        aliases = {name}
        if name == "hr":
            aliases |= {"human resources", "people team"}
        if name == "engineering":
            aliases |= {"engineers", "r&d"}
        if any(re.search(rf"\b{re.escape(alias)}\b", norm) for alias in aliases):
            entities.departments.append(department)
    entities.employees = lexicon.people(norm, tokens)
    entities.suppliers = lexicon.companies(lexicon.suppliers, norm, tokens)
    entities.customers = lexicon.companies(lexicon.customers, norm, tokens)
    entities.projects = lexicon.named(lexicon.projects, norm, ("code",))
    return entities


def quarter_from_period(period: str | None, today: date) -> tuple[int, int] | None:
    """(fiscal year, quarter) for period keys that denote a quarter."""
    if period in (None, "this_quarter"):
        return today.year, quarter_of(today)
    if period == "last_quarter":
        index = today.year * 4 + quarter_of(today) - 2
        return index // 4, index % 4 + 1
    match = re.fullmatch(r"(\d{4})-Q([1-4])", period or "")
    if match:
        return int(match.group(1)), int(match.group(2))
    return None
