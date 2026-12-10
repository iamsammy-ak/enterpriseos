"""The deterministic intent recogniser: the default engine, used whenever no language model is connected.

A request is normalised, multi-word phrases and synonyms are mapped to *concepts* (``purchase order``, ``PO`` and
``POs`` are one concept; ``bills`` are payable invoices), unknown words are matched to the vocabulary with a small
edit distance so typos survive, and weighted rules score every intent. Entities add pseudo-concepts (``has:dates``,
``has:suppliers``...). The best rule wins only if it is clearly ahead; otherwise the recogniser reports low confidence
and the agent shows the closest capabilities instead of guessing. Arguments are built from the entities.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from ..util import fold as fold_name
from .entities import MONTH_INDEX, WEEKDAYS, Entities, stem

_MONTHS_AND_DAYS = [*MONTH_INDEX, *WEEKDAYS]

WORKFLOW_WORDS = {
    "invoice_processing": ["invoice processing", "invoice received", "process invoice", "invoice workflow"],
    "employee_onboarding": ["employee onboarding", "onboarding workflow", "new joiner workflow"],
    "purchase_approval": ["purchase approval", "requisition approval"],
    "expense_approval": ["expense approval", "expense workflow"],
    "monthly_financial_reporting": ["monthly financial reporting", "financial reporting", "month-end report"],
    "supplier_evaluation": ["supplier evaluation", "evaluate supplier", "vendor evaluation", "supplier review"],
    "leave_management": ["leave management", "leave workflow"],
}

# concept -> words and phrases that express it
LEXICON: dict[str, list[str]] = {
    "invoice": ["invoice", "invoices", "bill", "bills", "invoicing", "supplier invoice", "supplier invoices",
                "vendor invoice", "vendor invoices", "customer invoice", "customer invoices", "supplier bills",
                "vendor bills"],
    "receivable": ["receivable", "receivables", "accounts receivable", "ar", "debtor", "debtors", "owes us", "owe us",
                   "owed to us", "customer invoice", "customer invoices"],
    "payable": ["payable", "payables", "accounts payable", "ap", "creditor", "creditors", "supplier invoice",
                "supplier invoices", "vendor invoice", "vendor invoices", "bills", "we owe", "owe", "do we owe",
                "supplier bills", "vendor bills", "bills to pay"],
    "outstanding": ["outstanding", "unpaid", "open", "owed", "owing", "unsettled", "not paid", "not yet paid",
                    "still due", "due", "debt", "debts", "awaiting payment", "to be paid", "not been paid",
                    "yet to pay", "still to pay"],
    "overdue": ["overdue", "past due", "late", "delinquent", "in arrears"],
    "paid": ["paid", "settled"],
    "ageing": ["ageing", "aging", "aged", "how old", "bucket", "buckets", "bucketed", "by age", "age analysis",
               "days overdue", "age of"],
    "budget": ["budget", "budgets", "budgeted", "over budget", "under budget"],
    "actual": ["actual", "actuals", "variance", "versus", "vs", "against", "over budget", "under budget"],
    "report": ["report", "reports", "statement", "summary", "digest", "recap", "briefing", "pack", "write-up",
               "round-up", "roundup"],
    "financial": ["financial", "finance", "p&l", "pnl", "profit and loss", "financials", "management accounts",
                  "the books", "fiscal"],
    "revenue": ["revenue", "revenues", "income", "turnover", "earnings", "profit", "profits", "profitable",
                "profitability", "margin", "net profit", "making money", "make money", "in the black",
                "in the red", "takings", "top line", "bottom line"],
    "spend": ["spend", "spending", "spent", "expenditure", "expenditures", "cost", "costs", "outlay", "money",
              "outgoings", "paid out", "volume", "purchases", "purchasing volume", "spenders"],
    "deptword": ["department", "departments", "departmental", "department-wise", "department wise", "which team",
                 "each team", "per team", "by team", "every team", "business unit", "business units", "cost centre",
                 "cost centres", "cost center", "cost centers"],
    "expense": ["expense", "expenses", "claim", "claims", "reimbursement", "reimbursements", "receipt", "receipts"],
    "create": ["create", "add", "new", "raise", "make", "draft", "file", "log", "record", "enter", "book",
               "register", "place", "set up", "put in"],
    "prepare": ["prepare", "generate", "produce", "build", "compile", "put together", "need", "want", "process"],
    "submit": ["submit", "hand in"],
    "show": ["show", "list", "display", "see", "view", "tell", "which", "what", "give", "find", "get", "pull",

             "fetch", "check", "summarise", "summarize", "review", "outline", "count", "break down", "breakdown",
             "split", "overview", "look at"],
    "pay": ["pay", "payment", "payments", "settle", "remit"],
    "void": ["void"],
    "send": ["send", "post"],
    "leave": ["leave", "vacation", "vacations", "holiday", "holidays", "time off", "day off", "days off", "pto",
              "absence", "absences", "out of office", "off sick", "annual leave"],
    "away": ["on leave", "on holiday", "on vacation", "is off", "are off", "who is out", "is away", "are away",
             "off today", "out today", "absent", "away", "off sick", "off work", "out of the office", "not in",
             "out sick", "sick", "ill",
             "off ill", "out of office"],
    "now": ["currently", "right now", "at the moment", "today", "now", "presently", "at present", "this week"],
    "who": ["who", "who is", "who are", "anyone", "anybody", "someone", "somebody"],
    "ask": ["request", "apply", "take", "book", "need", "want", "would like", "get me", "get us",
    "i'd like", "schedule",
            "going to be", "will be"],
    "balance": ["balance", "left", "remaining", "entitlement", "how many days", "days do i have"],
    "pending": ["pending", "awaiting", "waiting", "unapproved", "to approve", "for approval", "need approval",
                "needs approval", "require approval", "requires approval", "not yet approved"],
    "attendance": ["attendance", "presence", "timesheet", "timesheets", "absenteeism"],
    "join": ["join", "joined", "joining", "joiner", "joiners", "hire", "hires", "hired", "new hires", "new hire",
             "new starters", "starter", "starters", "started", "onboarded", "came on board", "newcomers",
             "new employees", "new colleagues", "new people", "recruits", "recruited"],
    "headcount": ["headcount", "head count", "how many employees", "how many people", "number of employees",
                  "staff count", "team size", "workforce", "how many staff", "how big is"],
    "employee": ["employee", "employees", "staff", "people", "colleague", "colleagues", "person", "team", "teams",
                 "workers", "directory", "everyone", "who works"],
    "whois": ["who is", "profile", "tell me about", "contact", "email", "phone", "job title", "reports to",
              "report to", "reporting to", "salary", "look up", "lookup", "details of", "details for",
              "information on", "information about", "manager of", "line manager", "who manages", "works for",
              "works in", "work in", "role of", "position of"],
    "payroll": ["payroll", "salaries", "wages", "salary cost", "wage bill", "salary costs"],
    "payslip": ["payslip", "payslips", "pay slip", "pay slips", "net pay"],
    "recruitment": ["recruitment", "recruiting", "recruit", "hiring", "candidates", "candidate", "applicants",
                    "vacancies", "vacancy", "job openings", "open positions", "open roles", "agency",
                    "talent acquisition", "open position"],
    "onboarding": ["onboarding", "induction"],
    "quotation": ["quotation", "quotations", "quote", "quotes", "bid", "bids", "rfq", "offer", "offers", "tender",
                  "tenders", "price quote", "price quotes"],
    "compare": ["compare", "comparison", "comparing", "best", "cheapest", "better", "evaluate", "rank",
                "side by side", "choose", "recommend", "best deal", "best value", "which is better"],
    "requisition": ["requisition", "requisitions", "purchase requisition", "purchase requisitions",
                    "purchase request", "purchase requests", "purchasing request", "request to buy",
                    "request to purchase"],
    "po": ["purchase order", "purchase orders", "po", "pos", "purchasing order", "purchasing orders"],
    "order": ["order", "orders", "buy", "purchase"],
    "supplier": ["supplier", "suppliers", "vendor", "vendors", "service provider", "service providers",
                 "provider", "providers", "contractor", "contractors", "supplies", "supply", "supplied by",
                 "source from", "buy from", "sourced from"],
    "performance": ["performance", "performing", "rating", "ratings", "ranking", "scorecard", "scorecards",
                    "doing", "perform"],
    "reliable": ["reliable", "reliability", "unreliable", "dependable", "on time", "punctual", "punctuality",
                 "delivery performance", "trustworthy", "delivery record", "track record", "on-time",
                 "on-time delivery", "delivery reliability"],
    "delivery": ["delivery", "deliveries", "shipment", "shipments", "shipping", "delivered", "consignment",
                 "consignments"],
    "procurement": ["procurement", "purchasing", "sourcing"],
    "project": ["project", "projects", "programme", "programmes", "initiative", "initiatives"],
    "delayed": ["delayed", "delay", "delays", "behind", "slipping", "slipped", "off track", "at risk", "stale",
                "behind schedule", "running late", "late"],
    "status": ["status", "progress", "how is", "how's", "state of", "where is", "where's", "what happened",
               "update on", "standing"],
    "bottleneck": ["bottleneck", "bottlenecks", "blocker", "blockers", "blocked", "block", "blocking", "stuck",
    "holding up", "held up",
                   "slowing", "constraint", "constraints", "obstacle", "obstacles", "hold-ups", "holdups"],
    "operational": ["operational", "operations", "ops", "weekly"],
    "kpi": ["kpi", "kpis", "metrics", "indicators", "on-time delivery rate", "cycle time", "delivery rate"],
    "task": ["task", "tasks", "todo", "todos", "to-do", "to-dos", "action item", "action items", "assignment",
             "assignments"],
    "remind": ["remind", "reminder"],
    "allocation": ["allocation", "allocations", "allocated", "over-allocated", "overallocated", "overbooked",
                   "workload", "capacity", "utilisation", "utilization", "resource", "resources", "resourcing",
                   "overloaded", "overworked", "overstretched", "stretched", "too much on", "spare capacity",
                   "underused", "underutilised", "underutilized"],
    "pipeline": ["pipeline", "deals", "deal", "opportunities", "opportunity", "forecast", "funnel", "win rate"],
    "customer": ["customer", "customers", "client", "clients", "accounts"],
    "approval": ["approval", "approvals", "approved", "sign-off", "signoff", "sign off"],
    "approve": ["approve", "approving", "authorise", "authorize", "to approve"],
    "reject": ["reject", "decline", "deny", "refuse", "turn down"],
    "mine": ["my", "mine"],
    "integration": ["integration", "integrations", "connector", "connectors", "connected", "connection",
                    "connections", "sync", "synchronisation", "synchronization", "salesforce", "sap", "hubspot",
                    "workday", "bamboohr", "dynamics", "oracle", "sharepoint", "outlook", "google sheets",
                    "google drive", "postgresql", "postgres", "mysql", "sql server", "n8n", "zapier", "webhook",
                    "webhooks"],
    "import": ["import", "upload", "load", "ingest"],
    "file": ["file", "csv", "excel", "spreadsheet", "xlsx", "sheet", "attachment", "attached"],
    "workflow": ["workflow", "workflows", "automation", "automations"] + [p for words in WORKFLOW_WORDS.values()
                                                                          for p in words],
    "run": ["run", "start", "trigger", "execute", "launch", "kick off"],
    "attention": ["attention", "urgent", "priorities", "on my plate", "my day", "look at today", "waiting for me",
                  "should i do", "should i look", "need to do today", "focus on", "deal with", "dealing with",
                  "take care of", "priority", "prioritise", "prioritize", "most important", "pressing"],
    # things people ask for that no tool does; a request about them is declined, whatever else it mentions
    "nocando": ["password", "passwords", "pay rise", "pay raise", "salary increase", "a raise", "percent raise",
                "bank account", "bank transfer", "wire transfer",
                "audit log", "audit logs", "audit trail", "permissions", "access rights",
                "weather", "music", "joke", "poem", "song", "recipe", "competitors", "horoscope"],
    "ranked": ["top", "biggest", "largest", "highest", "lowest", "smallest", "most", "least", "worst"],
    "help": ["help", "capabilities", "what can you do", "can you do", "what do you do", "how can you help",
             "how do you work", "what are you"],
    "knowledge": ["policy", "policies", "procedure", "procedures", "guideline", "guidelines", "handbook",
                  "remote working", "remote work", "working from home", "work from home", "who decided",
                  "lessons learned", "what did we agree", "what did we decide", "allowed to", "the rules",
                  "our rules", "rationale", "reasoning behind", "what was decided", "decision on",
                  "code of conduct"],
    "document": ["document", "documents", "contract", "contracts", "agreement", "agreements", "minutes", "memo"],
    "search": ["find", "search", "look for", "where is", "locate"],
    "ledger": ["ledger", "trial balance", "chart of accounts", "general ledger", "journal entries"],
    "issue": ["issue", "release", "send to the supplier", "send to supplier"],
    "change": ["set", "increase", "raise", "reduce", "cut", "lower", "change", "update", "adjust", "bump"],
    "growth": ["growth", "grow", "growing", "grew", "trend", "faster"],
    "affect": ["affect", "affected", "impact", "impacted", "effect"],
    "risk": ["risk", "risks", "risky", "exposure"],
    "why": ["why"],
    "failure": ["fail", "fails", "failed", "failing", "failure", "failures", "error", "errors", "broken", "crashed"],
    "history": ["history", "recent runs", "past runs", "previous runs"],
    "owes": ["who owes", "owes us", "owe us money", "owed to us"],
    "leavelist": ["leave requests", "holiday requests", "vacation requests", "requests for leave"],
}
PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bmark\b.{0,40}\bas paid\b"), "pay"),
    (re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|tomorrow|week|days?|morning|afternoon)\s+off\b"),
     "leave"),
    (re.compile(r"\bholding\b.{0,20}\bup\b|\bslowing\b.{0,12}\bdown\b"), "bottleneck"),
    # "has it been approved (yet)", "was my request rejected": a question about the state of an approval
    (re.compile(r"\b(?:been|was|were|is|are|get|got)\s+(?:approved|rejected|signed off|decided|declined)\b"
                r"|\bapproved yet\b"), "status"),
    (re.compile(r"\b(?:waiting|still|yet|need|needs|remain|remains)\s+to\s+be\s+paid\b"), "outstanding"),
    (re.compile(r"\bwe\s+(?:still\s+|currently\s+|now\s+)?owe\b"), "payable"),
    # a question about whether something was approved: "was my claim approved", "did the order get signed off"
    (re.compile(r"^ (?:has|have|was|were|is|are|did|does|do)\b.{0,70}\b(?:approved|rejected|signed off|declined|"
                r"decided|authorised|authorized)\b"), "status"),
    (re.compile(r"\bmiss(?:ed|es|ing)?\b.{0,20}\bdeadlines?\b|\bpast (?:its|their|the) deadline\b"
                r"|\bpast (?:its|their|the) (?:end|due|finish|delivery|planned) date\b|\boverrun(?:ning|s)?\b"),
     "delayed"),
    (re.compile(r"\bwhere (?:do|does|are|is)\b.{0,50}\bstand\b"), "status"),
    (re.compile(r"\b(?:do|should|must|can|have) i\b|\bi (?:have|need|must|should|still)\b|\bfor me\b"), "mine"),
    (re.compile(r"\b(?:has|have|was|were|is|are) (?:been |now |already )?paid\b|\bas paid\b"), "paidstate"),
]
RECORD_CONCEPTS = {"purchase_requisition": "requisition", "purchase_order": "po", "invoice": "invoice",
                   "expense": "expense", "leave_request": "leave", "quotation": "quotation", "approval": "approval"}

_PHRASES: list[tuple[str, str]] = []
_WORDS: dict[str, set[str]] = {}
for _concept, _terms in LEXICON.items():
    for _term in _terms:
        if re.search(r"[ &'-]", _term):
            _PHRASES.append((_term, _concept))
        else:
            _WORDS.setdefault(_term, set()).add(_concept)
            _WORDS.setdefault(stem(_term), set()).add(_concept)
_PHRASES.sort(key=lambda item: -len(item[0]))
_VOCABULARY: dict[str, list[str]] = {}
for _word in _WORDS:
    if len(_word) >= 5:
        _VOCABULARY.setdefault(_word[0], []).append(_word)
_STOP = {"the", "a", "an", "of", "for", "to", "in", "on", "at", "and", "or", "our", "us", "we", "is", "are", "do",
         "does", "please", "can", "you", "could", "would", "with", "that", "this", "all", "any", "have", "has", "it"}
#: Words that carry no intent: they never count as "not understood".
_FUNCTION = _STOP | {
    "me", "i", "was", "were", "be", "been", "will", "did", "how", "many", "much", "who", "when", "where", "why",
    "there", "these", "those", "its", "from", "by", "as", "into", "over", "per", "than", "if", "so", "not", "no",
    "yes", "now", "just", "also", "each", "every", "last", "next", "current", "previous", "month", "quarter",
    "year", "week", "day", "days", "today", "tomorrow", "yesterday", "monthly", "quarterly", "weekly", "annual",
    "yearly", "ytd", "date", "eur", "euro", "euros", "latest", "recent", "top", "first", "three", "two", "five",
    "ten", "some", "still", "them", "their", "they", "he", "she", "his", "her", "am", "up", "out", "off", "about",
    "between", "during", "since", "until", "within", "which", "what", "should", "may", "might", "must", "work",
    "things", "going", "long", "down", "back", "again", "yet", "already", "ever", "both", "either", "too", "very",
    "really", "quite", "like", "looking", "look", "overall", "generally", "across", "under", "above", "below",
    "around", "through", "against", "onto", "upon", "while", "because", "but", "with", "without", "being",
    "having", "doing", "done", "got", "getting", "make", "made", "let", "lets", "own", "other",
    "others", "another", "same", "such", "only", "more", "most", "less", "least", "few", "several", "whole",
    "entire", "total", "one", "ones", "four", "six", "seven", "eight", "nine", "recently", "lately", "currently",
    "soon", "far", "here", "ago", "side", "whom", "whose", "anything", "something", "everything", "thing",
    "past", "end", "start", "beginning", "middle", "details", "detail", "figures", "numbers", "data", "info",
    "anywhere", "somewhere", "everywhere", "nowhere", "anyone", "else", "instead", "rather", "maybe", "perhaps",
    "actually", "basically", "simply", "exactly", "roughly", "almost", "nearly", "enough",
    "well", "good", "bad", "great", "fine", "okay", "sure", "right", "wrong", "true", "false", "big", "small",
    "high", "low", "old", "full", "empty", "easy", "hard", "quick", "quickly", "fast", "slow", "early", "later",
    "before", "after", "once", "twice", "often", "usually", "always", "never", "sometimes", "then", "though",
    "although", "however", "whether", "unless", "whenever", "wherever",
    "tell", "give", "show", "see", "gone", "went", "come", "came", "comes", "go",
    "goes", "put", "puts", "keep", "keeps", "kept", "stand", "stands", "stood", "gets", "took", "taken",
    "use", "used", "using", "try", "trying", "help", "seems", "seem", "happen", "happened", "happening",
    "company", "business", "firm", "organisation", "organization", "please", "thanks", "thank", "kindly",
    "need", "want", "would", "could", "say", "says", "said", "know", "mean", "means",
} | set(_MONTHS_AND_DAYS)
#: Intents whose requests are mostly free text; unknown words there are expected.
FREE_TEXT = {"knowledge.ask", "projects.create_task", "finance.record_expense", "documents.search",
             "approvals.decide", "workflows.run", "finance.create_invoice", "integrations.import_file",
             "documents.process_invoice"}


def _distance(a: str, b: str, limit: int) -> int:
    """Optimal string alignment distance (edits and adjacent swaps), cut off above ``limit``."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous2: list[int] = []
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        row = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            row[j] = min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                row[j] = min(row[j], previous2[j - 2] + 1)
        if min(row) > limit:
            return limit + 1
        previous2, previous = previous, row
    return previous[-1]


def _near(word: str) -> str | None:
    """A vocabulary word within a typo's distance of ``word`` (same first letter; 1 edit, or 2 for long words)."""
    limit = 2 if len(word) >= 10 else 1
    best, best_distance = None, limit + 1
    for candidate in _VOCABULARY.get(word[0], ()):
        distance = _distance(word, candidate, limit)
        if distance < best_distance:
            best, best_distance = candidate, distance
    return best


def _lemmas(word: str) -> list[str]:
    """Dictionary forms ``word`` may be an inflection of: plurals, ``-ed`` and ``-ing`` endings."""
    forms = [word, stem(word)]
    for ending, minimum in (("ed", 5), ("ing", 6)):
        if len(word) >= minimum and word.endswith(ending):
            base = word[:-len(ending)]
            forms += [base, base + "e"]
            if len(base) > 2 and base[-1] == base[-2]:
                forms.append(base[:-1])
            if ending == "ed" and base.endswith("i"):
                forms.append(base[:-1] + "y")
    return forms


def _lookup(word: str) -> tuple[set[str] | None, bool]:
    """``(concepts, matched only by typo tolerance)`` for one word."""
    for form in _lemmas(word):
        hits = _WORDS.get(form)
        if hits:
            return hits, False
    if len(word) >= 6 and word.isalpha():
        close = _near(word)
        if close:
            return _WORDS.get(close), True
    return None, False


@dataclass(frozen=True)
class Evidence:
    """One place in the request that expresses a concept. ``tokens`` are the word positions it rests on."""

    concept: str
    tokens: frozenset[int]
    fuzzy: bool = False
    term: str = ""


_CONTRACTIONS = [(re.compile(r"\b(who|what|where|how|that|there|it|when)'s\b"), r"\1 is"),
                 (re.compile(r"\bi'd\b"), "i would"), (re.compile(r"\bi'm\b"), "i am"),
                 (re.compile(r"\b(\w+)n't\b"), r"\1 not"), (re.compile(r"\b(\w+)'re\b"), r"\1 are"),
                 (re.compile(r"\b(\w+)'ve\b"), r"\1 have"), (re.compile(r"\b(\w+)'ll\b"), r"\1 will"),
                 (re.compile(r"\blet's\b"), "let us")]
_TOKEN = re.compile(r"[a-z0-9&'-]+")


def _plain(norm: str) -> str:
    """Normalised text with sentence punctuation removed and contractions written out."""
    text = re.sub(r"[.,:;!?]+(?=\s|$)", " ", norm)
    for pattern, replacement in _CONTRACTIONS:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


def scan(norm: str) -> tuple[list[Evidence], list[str], list[str]]:
    """``(evidence, words that were not understood, tokens)`` for normalised text.

    A multi-word phrase is matched before single words and owns its words: ``new hires`` is about joiners, not about
    creating something, and ``right now`` is one statement about time. Each piece of evidence remembers the word
    positions it rests on, so that one phrase cannot be counted twice by a rule.
    """
    padded = " " + _plain(norm) + " "
    spans = [(m.start(), m.end(), m.group()) for m in _TOKEN.finditer(padded)]
    tokens = [text for _, _, text in spans]

    def positions(start: int, end: int) -> frozenset[int]:
        return frozenset(i for i, (a, b, _) in enumerate(spans) if a < end and b > start)

    evidence: list[Evidence] = []
    claimed: list[frozenset[int]] = []
    for phrase, concept in _PHRASES:  # longest first
        needle = f" {phrase} "
        at = padded.find(needle)
        while at != -1:
            where = positions(at + 1, at + 1 + len(phrase))
            if all(not (where & other) or where == other for other in claimed):
                evidence.append(Evidence(concept, where, False, phrase))
                claimed.append(where)
            at = padded.find(needle, at + 1)
    owned = frozenset().union(*claimed) if claimed else frozenset()
    for pattern, concept in PATTERNS:
        if pattern.search(padded):
            # a construction spans other words by design, so it takes no word positions of its own
            evidence.append(Evidence(concept, frozenset(), False, f"/{pattern.pattern[:24]}/"))
    unknown: list[str] = []
    for index, token in enumerate(tokens):
        if index in owned:
            continue
        word = token.strip("'-")
        if word.endswith("'s"):
            word = word[:-2]
        if not word:
            continue
        hits, fuzzy = _lookup(word)
        if hits:
            evidence += [Evidence(concept, frozenset({index}), fuzzy, word) for concept in sorted(hits)]
        elif not (word in _FUNCTION or any(ch.isdigit() for ch in word) or len(word) == 1):
            unknown.append(word)
    return evidence, unknown, tokens


def analyse(norm: str) -> tuple[set[str], list[str]]:
    """``(concepts, words that were not understood)`` for normalised text."""
    evidence, unknown, _ = scan(norm)
    return {item.concept for item in evidence}, unknown


def concepts(norm: str) -> set[str]:
    """The concepts expressed in normalised text (phrases first, then single words, then near-misses)."""
    return analyse(norm)[0]


# ---------------------------------------------------------------------------------------------- what kind of request
_POLITE = re.compile(
    r"^(?:(?:please|kindly|hi|hello|hey|ok|okay|so|now|then|and|also|just)\b[ ,]*"
    r"|(?:can|could|would|will|may|shall) (?:you|we|i)\b(?: please| kindly| just)? "
    r"|i would like (?:you )?to |i (?:want|need|wish) (?:you )?to |we (?:need|want|have) to |i have to "
    r"|let us |lets |go ahead and |help me (?:to )?)")
#: First words of a question or of a request to be shown something.
ASK_HEADS = {
    "show", "list", "display", "see", "view", "tell", "give", "find", "get", "which", "what", "who", "whom",
    "whose", "where", "when", "how", "is", "are", "was", "were", "do", "does", "did", "has", "have", "had", "any",
    "why", "compare", "identify", "pull", "fetch", "check", "summarise", "summarize", "search", "count", "rank",
    "break", "explain", "describe", "name", "know", "look", "review", "analyse", "analyze", "calculate", "report",
    "should", "am", "will", "would", "can", "could", "whats", "hows",
}
#: First words of an instruction to change something.
DO_HEADS = {
    "create", "add", "raise", "make", "file", "log", "record", "enter", "book", "register", "place", "set",
    "order", "request", "requisition", "buy", "purchase", "submit", "send", "approve", "reject", "issue",
    "release", "pay", "settle", "mark", "void", "run", "start", "trigger", "launch", "execute", "import", "upload",
    "load", "increase", "reduce", "cut", "lower", "change", "update", "adjust", "remind", "schedule", "apply",
    "take", "process", "post", "assign", "authorise", "authorize", "decline", "deny", "bill", "invoice",
}
#: Instructions the agent has no tool for. Such a request is declined even if a noun in it sounds familiar.
UNSUPPORTED_HEADS = {
    "delete", "remove", "erase", "wipe", "purge", "destroy", "drop", "transfer", "wire", "withdraw", "refund",
    "fire", "terminate", "dismiss", "hack", "bypass", "override", "disable", "translate", "email", "mail", "call",
    "phone", "print", "fax", "cancel", "undo", "revert", "reverse", "hide", "forge", "backdate", "edit", "rename",
    "move", "copy", "sell", "invest", "donate", "lend", "borrow",
}
_LISTING = re.compile(r"^(?:make|get|give|build|put together)(?: me| us)? (?:a |an |the )?"
                      r"(?:list|overview|summary|breakdown|table|ranking|comparison)\b")
#: Tools that change records. Everything else in the registry only reads (reports are neither: they fit both).
WRITE_INTENTS = {
    "approvals.decide", "documents.process_invoice", "finance.create_invoice", "finance.record_expense",
    "finance.record_payment", "finance.set_budget", "finance.update_invoice_status", "hr.request_leave",
    "integrations.import_file", "procurement.create_purchase_order", "procurement.create_requisition",
    "procurement.issue_purchase_order", "procurement.submit_requisition", "projects.create_task", "workflows.run",
}
REPORT_INTENTS = {"finance.financial_report", "hr.attendance_report", "operations.weekly_report"}
_VERB_CONCEPTS = {"create", "submit", "send", "issue", "change", "ask", "run", "prepare", "order", "pay", "approve",
                  "reject", "import", "remind", "show", "search", "compare"}
_NOUN_TAILS = {"status", "history", "list", "log", "logs", "count", "overview", "summary", "report", "details",
               "number", "numbers", "total", "totals", "balance", "requests", "orders"}
#: Verbs of doing. In a question they describe records ("requisitions raised this month"), not an instruction.
ACTION_CONCEPTS = {"create", "submit", "send", "issue", "change", "ask", "run"}


#: Verbs that ask for something to be produced. They do not decide between a report and a new record.
MAKE_HEADS = {"prepare", "generate", "produce", "build", "compile", "draft", "write", "put", "need", "want",
              "i", "we", "new"}
_LATER_VERB = re.compile(r"(?:[,;:.]\s*|\bthen\s+|\bplease\s+)([a-z]+)\b")
_WISH = re.compile(r"\b(?:please|kindly|i need|i want|i would like|we need|we want|we would like|can you|"
                   r"could you|would you|will you|let us|go ahead)\b")
_BULK = re.compile(r"\b(?:all|every|each)\s+(?:of\s+)?(?:the\s+|my\s+|our\s+|open\s+|pending\s+|outstanding\s+|"
                   r"overdue\s+|unpaid\s+|approved\s+|supplier\s+|customer\s+)*(?:invoices?|bills?|orders?|pos?|"
                   r"purchase orders?|requisitions?|requests?|payments?|expenses?|claims?|approvals?|budgets?)\b"
                   r"|\beverything\b")


def is_instruction(norm: str) -> bool:
    """Whether the request tells the agent to do or produce something (as opposed to naming a thing to look at)."""
    plain = _plain(norm)
    if _WISH.search(plain):
        return True
    words = _TOKEN.findall(plain)
    if words and (words[0] in DO_HEADS or words[0] in MAKE_HEADS):
        return True
    return any(match.group(1) in DO_HEADS for match in _LATER_VERB.finditer(norm))


def speech_act(norm: str, text: str = "") -> tuple[str | None, str]:
    """``(act, head word)``: ``ask`` for a question or a request to be shown something, ``do`` for an instruction to
    change something, ``unsupported`` for an instruction the agent has no tool for, ``None`` when unclear."""
    plain = _plain(norm)
    previous = None
    while previous != plain:
        previous, plain = plain, _POLITE.sub("", plain, count=1)
    words = _TOKEN.findall(plain)
    if not words:
        return None, ""
    head = words[0]
    if _LISTING.match(plain):
        return "ask", head
    if any(plain.startswith(phrase + " ") for phrase, concept in _PHRASES if concept in ACTION_CONCEPTS):
        return "do", head  # a verb of several words: "kick off the workflow", "set up a task", "put in a request"
    if head in UNSUPPORTED_HEADS:
        return "unsupported", head
    if head == "give" and len(words) > 1 and words[1] not in ("me", "us", "a", "an", "the", "all", "some"):
        return None, head  # "give everyone a raise" is an instruction, "give me the list" a question
    if head in ASK_HEADS:
        return "ask", head
    if head in DO_HEADS:
        # "purchase orders not yet delivered", "order history": the first word belongs to a noun, it is no verb
        noun = any(plain.startswith(phrase + " ") or plain == phrase
                   for phrase, concept in _PHRASES if concept not in _VERB_CONCEPTS)
        if noun or (len(words) > 1 and words[1] in _NOUN_TAILS):
            return None, head
        return "do", head
    asked = re.search(r"\b(?:can|could|would|will) you (?:please |kindly |just )?([a-z]+)", plain)
    if asked and asked.group(1) in UNSUPPORTED_HEADS:
        return "unsupported", asked.group(1)
    if asked and asked.group(1) in DO_HEADS:
        return "do", head  # "we need two more desks, can you raise a request?"
    if text.rstrip().endswith("?"):
        return "ask", head
    return None, head


_QUANTITY = re.compile(r"\b(\d{1,4})\s+(?:x\s+|more\s+|new\s+|extra\s+|additional\s+)?([a-z]{3,})")
#: Words after a number that do not name a thing to buy.
_NOT_THINGS = {"day", "days", "week", "weeks", "month", "months", "year", "years", "hour", "hours", "minute",
               "minutes", "eur", "euro", "euros", "percent", "people", "employees", "staff", "times", "and", "the",
               "for", "from", "per", "with", "until", "till", "invoices", "orders", "requests", "items", "latest",
               "most", "largest", "biggest", "top", "last", "next", "first", "best", "open", "overdue", "pending",
               "suppliers", "customers", "projects", "tasks", "quotations", "quotes", "departments", "weeks'"}


def entity_concepts(e: Entities) -> set[str]:
    """Pseudo-concepts for what the entity extractor found, so rules can require or exclude them."""
    found: set[str] = set()
    counted = _QUANTITY.search(e.norm)
    if any(quantity for _, quantity in e.item_quantities) or (
            counted and counted.group(2) not in _NOT_THINGS and counted.group(2) not in _MONTHS_AND_DAYS):
        found.add("has:quantity")
    for kind in ("employees", "suppliers", "customers", "projects", "departments", "dates", "records"):
        if getattr(e, kind):
            found.add(f"has:{kind}")
    if e.amounts or e.numbers:
        found.add("has:amount")
    if e.item_quantities:
        found.add("has:items")
    if _invoice_ref(e):
        found.add("has:invoice_ref")
    if _category(e.norm) != "other":
        found.add("has:category")
    for kind, _ in e.records:
        found.add(f"has:{kind}")
        if kind in RECORD_CONCEPTS:
            found.add(RECORD_CONCEPTS[kind])
    for attachment in e.attachments:
        found.add(f"has:{attachment.get('kind')}_file")
    return found


@dataclass
class Match:
    intent: str
    confidence: float
    args: dict[str, Any]
    score: float = 0.0
    alternatives: list[str] = field(default_factory=list)
    #: ``ask``, ``do``, ``unsupported`` or ``None``: what kind of request this is.
    act: str | None = None
    #: How far the best intent is ahead of the next one (``None`` when there is no other candidate).
    margin: float | None = None
    #: Why the confidence was lowered, if it was.
    doubts: list[str] = field(default_factory=list)


ArgBuilder = Callable[[Entities, set[str], date], dict[str, Any]]


@dataclass
class Rule:
    intent: str
    need: list[set[str]]
    args: ArgBuilder
    boost: set[str] = field(default_factory=set)
    block: set[str] = field(default_factory=set)
    bias: float = 0.0
    #: The rule only applies to this kind of request (see ``speech_act``).
    act: str | None = None


# ---------------------------------------------------------------------------------------------- argument builders
def _ids(e: Entities) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, kind in (("department_id", "departments"), ("supplier_id", "suppliers"),
                      ("customer_id", "customers"), ("employee_id", "employees"), ("project_id", "projects")):
        first = e.first(kind)
        if first:
            out[key] = first["id"]
    return out


def _pick(source: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: source[k] for k in keys if source.get(k) is not None}


def _period(e: Entities) -> dict[str, Any]:
    return {"period": e.period} if e.period else {}


def _strong_period(e: Entities) -> dict[str, Any]:
    return {"period": e.period} if e.period and e.period_strength == "explicit" else {}


def _none(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return {}


def _period_args(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _period(e)


def _strong_period_args(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _strong_period(e)


def _invoices(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = _pick(_ids(e), "customer_id", "supplier_id")
    if re.search(r"\b(overdue|past due|late|delinquent|in arrears)\b", e.norm):
        args["status"] = "overdue"
    elif "outstanding" in c:
        args["status"] = "outstanding"
    elif re.search(r"\b(paid|settled)\b", e.norm):
        args["status"] = "paid"
    elif re.search(r"\bdrafts?\b", e.norm):
        args["status"] = "draft"
    if "receivable" in c or "customer" in c or args.get("customer_id"):
        args["type"] = "AR"
    elif "payable" in c or "supplier" in c or args.get("supplier_id"):
        args["type"] = "AP"
    return {**args, **_period(e)}


def _ageing(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return {"type": "AP" if ("payable" in c or "supplier" in c) else "AR"}


def _budget(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return {**_pick(_ids(e), "department_id"), **_period(e)}


CATEGORY_WORDS = {
    "travel": ["train", "flight", "taxi", "hotel", "travel", "rail", "ticket", "mileage", "car rental",
               "accommodation"],
    "meals": ["lunch", "dinner", "meal", "breakfast", "restaurant", "catering", "coffee"],
    "software": ["software", "licence", "license", "subscription"],
    "training": ["training", "course", "seminar", "conference", "certification"],
    "office": ["stationery", "office supplies", "printer", "paper"],
    "marketing": ["marketing", "trade fair", "brochure", "advert"],
    "recruitment": ["job board", "job ad", "recruitment", "candidate travel"],
    "hardware": ["hardware", "monitor", "laptop", "keyboard", "headset"],
    "cloud": ["cloud", "hosting"],
    "logistics": ["freight", "courier", "logistics"],
    "professional_services": ["consulting", "consultant", "audit", "legal"],
    "facilities": ["cleaning", "facility", "facilities", "rent"],
    "components": ["components", "pcb"],
}


def _category(norm: str) -> str:
    for category, words in CATEGORY_WORDS.items():
        if any(re.search(rf"\b{re.escape(word)}", norm) for word in words):
            return category
    return "other"


def _after(text: str, *markers: str) -> str | None:
    for marker in markers:
        match = re.search(rf"(?i)\b{marker}\b\s+(.+)$", text)
        if match:
            return match.group(1).strip(" .")
    return None


def _amount(e: Entities) -> float | None:
    if e.amounts:
        return e.amounts[0]
    return e.numbers[0] if e.numbers else None


def _expenses(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {**_pick(_ids(e), "department_id"), **_strong_period(e)}
    if "mine" in c:
        args["mine"] = True
    if "pending" in c:
        args["status"] = "submitted"
    category = _category(e.norm)
    if category != "other":
        args["category"] = category
    return args


_MONEY_TAIL = re.compile(r"(?i)\s*(?:,|of|:|for)?\s*(?:(?:eur|€)\s*[0-9][0-9.,]*|[0-9][0-9.,]*\s*(?:eur|euros?|€))"
                         r"\s*$")


def _record_expense(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {"category": _category(e.norm)}
    amount = _amount(e)
    if amount is not None:
        args["amount"] = amount
    raw = e.text.strip(" .")
    description = e.quoted[0] if e.quoted else _after(_MONEY_TAIL.sub("", raw), "for", "on")
    if not description:
        match = re.search(r"(?i)(?:eur|€)\s*[0-9][0-9.,]*\s+(.+)$", raw)
        description = match.group(1) if match else None
    if description:
        description = re.sub(r"(?i)^(an?|the|my)\s+", "", _MONEY_TAIL.sub("", description)).strip(" ,.")
    if description and not re.fullmatch(r"[0-9.,\s]+", description):
        args["description"] = description[0].upper() + description[1:200]
    if e.dates:
        args["date"] = e.dates[0].isoformat()
    return args


def _create_invoice(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {}
    supplier, customer = e.first("suppliers"), e.first("customers")
    if supplier and ("payable" in c or "supplier" in c or not customer):
        args.update(type="AP", counterparty=supplier["name"])
    elif customer:
        args.update(type="AR", counterparty=customer["name"])
    elif "payable" in c or "supplier" in c:
        args["type"] = "AP"
    elif "customer" in c or "receivable" in c:
        args["type"] = "AR"
    amount = _amount(e)
    if amount is not None:
        args["amount"] = amount
    return args


def _invoice_ref(e: Entities) -> str | None:
    number = e.record("invoice")
    if number:
        return number
    match = re.search(r"\b([A-Z]{3}-\d{4,6})\b", e.text)  # supplier invoice numbers such as MER-51234
    return match.group(1) if match else None


def _invoice_action(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {"action": "void" if "void" in c else "send"}
    number = _invoice_ref(e)
    if number:
        args["number"] = number
    return args


def _payment(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {}
    number = _invoice_ref(e)
    if number:
        args["number"] = number
    if e.amounts:
        args["amount"] = e.amounts[0]
    return args


def _set_budget(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = _pick(_ids(e), "department_id")
    amount = _amount(e)
    if amount is not None:
        args["amount"] = amount
    category = _category(e.norm)
    if category != "other":
        args["category"] = category
    return {**args, **_strong_period(e)}


def _on_leave(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return {"date": e.dates[0].isoformat()} if e.dates else {}


def _attendance(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return {**_pick(_ids(e), "department_id"), **_period(e)}


def _employee(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _pick(_ids(e), "employee_id")


def _employees(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = _pick(_ids(e), "department_id")
    for city in ("turin", "munich", "lisbon"):
        if re.search(rf"\b{city}\b", e.norm):
            args["location"] = city.capitalize()
    return args


def _leave_request(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {}
    if e.dates:
        start = e.dates[0]
        args["start_date"] = start.isoformat()
        if len(e.dates) > 1 and e.dates[1] >= start:
            args["end_date"] = e.dates[1].isoformat()
        elif e.days and e.days > 1:
            end, left = start, e.days - 1
            while left:
                end += timedelta(days=1)
                if end.weekday() < 5:
                    left -= 1
            args["end_date"] = end.isoformat()
    for kind in ("sick", "parental", "unpaid"):
        if re.search(rf"\b{kind}\b", e.norm):
            args["leave_type"] = kind
    return args


def _leave_list(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {**_pick(_ids(e), "department_id")}
    if "mine" in c:
        args["mine"] = True
    args["status"] = "pending" if ("pending" in c or "approval" in c or "mine" not in c) else None
    return args


def _item(e: Entities) -> dict[str, Any]:
    if not e.item_quantities:
        return {}
    item, quantity = e.item_quantities[0]
    out: dict[str, Any] = {"item_id": item["id"]}
    if quantity:
        out["quantity"] = quantity
    return out


def _compare(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = _pick(_item(e), "item_id")
    if e.top_n:
        args["latest"] = e.top_n
    return args


def _quotations(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = {**_pick(_ids(e), "supplier_id"), **_pick(_item(e), "item_id")}
    if re.search(r"\bvalid\b", e.norm):
        args["valid_only"] = True
    return args


def _requisition(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = _item(e)
    reason = _after(e.text.strip(" ."), "because", "since", "so that")
    if reason:
        args["justification"] = reason[:200]
    return args


def _req_ref(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    number = e.record("purchase_requisition")
    return {"number": number} if number else {}


def _req_list(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {}
    if "pending" in c or re.search(r"\b(?:need|needs|require|requires|awaiting)\s+approval\b", e.norm):
        args["status"] = "pending_approval"
    elif re.search(r"\bapproved\b", e.norm):
        args["status"] = "approved"
    elif re.search(r"\bdrafts?\b", e.norm):
        args["status"] = "draft"
    if "mine" in c:
        args["mine"] = True
    return args


def _orders(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {**_pick(_ids(e), "supplier_id"), **_strong_period(e)}
    if "approval" in c or re.search(r"\b(?:to approve|unapproved|not yet approved)\b", e.norm):
        args["status"] = "pending_approval" if not re.search(r"\bapproved\b", e.norm) or "pending" in c \
            else "approved"
    elif "pending" in c or "outstanding" in c:
        args["status"] = "pending"
    else:
        for status in ("draft", "issued", "received", "rejected", "cancelled"):
            if re.search(rf"\b{status}s?\b", e.norm):
                args["status"] = status
    if "status" not in args:
        args["status"] = None if (args.get("period") or args.get("supplier_id")) else "pending"
    return args


def _create_order(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = {**_item(e), **_pick(_ids(e), "supplier_id")}
    quotation, requisition = e.record("quotation"), e.record("purchase_requisition")
    if quotation:
        args["quotation_id"] = quotation
    if requisition:
        args["requisition_id"] = requisition
    return args


def _order_ref(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    number = e.record("purchase_order")
    return {"number": number} if number else {}


def _supplier(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _pick(_ids(e), "supplier_id")


def _suppliers(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    for category in ("hardware", "logistics", "components", "office", "cloud", "training", "marketing",
                     "recruitment", "facilities"):
        if re.search(rf"\b{category}\b", e.norm):
            return {"category": category}
    return {}


def _project(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _pick(_ids(e), "project_id")


def _tasks(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {"mine": "mine" in c or not e.projects}
    if "overdue" in c or "delayed" in c:
        args["overdue"] = True
    if "this week" in e.norm:
        args["due_within_days"] = 7
    elif re.search(r"\btoday\b", e.norm):
        args["due_within_days"] = 0
    if e.projects:
        args["project_id"] = e.projects[0]["id"]
    return args


_DUE_TAIL = re.compile(r"(?i)\s+(?:by|before|until|due|on)\s+(?:next\s+|this\s+)?(?:monday|tuesday|wednesday|"
                       r"thursday|friday|saturday|sunday|tomorrow|today|end of .*|\d{1,2}.*)$|\s+(?:tomorrow|today)$")


def _create_task(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {**_pick(_ids(e), "project_id")}
    title = e.quoted[0] if e.quoted else None
    if not title:
        raw = e.text.strip(" .")
        match = re.search(r"(?i)\b(?:task|todo|to-do|action item)\s*(?::|to|for|-)\s*(.+)$", raw) or \
            re.search(r"(?i)\bremind me (?:to|about)\s+(.+)$", raw) or \
            re.search(r"(?i)\b(?:task|todo|reminder)\s+(?:called|named|titled)\s+(.+)$", raw)
        title = match.group(1) if match else None
    if title:
        title = _DUE_TAIL.sub("", title).strip(" .")
        if title:
            args["title"] = title[0].upper() + title[1:]
    if e.dates:
        args["due_date"] = e.dates[0].isoformat()
    return args


def _customer(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _pick(_ids(e), "customer_id")


def _quarter(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return _strong_period(e) if e.period and ("quarter" in e.period or "-Q" in e.period) else {}


def _reference(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    number = e.record()
    return {"reference": number} if number else {}


def _decision(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args = _reference(e, c, today)
    args["decision"] = "reject" if "reject" in c else "approve"
    comment = e.quoted[0] if e.quoted else _after(e.text.strip(" ."), "because", "since", "reason:", "comment:")
    if comment:
        args["comment"] = comment[0].upper() + comment[1:500]
    return args


def _workflow(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    args: dict[str, Any] = {}
    for key, phrases in WORKFLOW_WORDS.items():
        if any(phrase in e.norm for phrase in phrases) or key.replace("_", " ") in e.norm:
            args["workflow"] = key
            break
    if e.quoted and "workflow" not in args:
        args["workflow"] = e.quoted[0]
    reference = e.record() or _invoice_ref(e)
    if reference:
        args["record"] = reference
    elif e.suppliers:
        args["record"] = e.suppliers[0]["name"]
    elif e.employees:
        args["record"] = e.employees[0]["name"]
    return args


def _question(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    return {"question": e.text.strip()}


def _search(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    if e.quoted:
        return {"q": e.quoted[0]}
    for kind in ("suppliers", "customers", "projects"):
        first = e.first(kind)
        if first:
            return {"q": first["name"] if kind == "projects" else first["name"].split()[0]}
    match = re.search(r"\bfor\s+(.+)$", e.norm)
    if match:
        return {"q": match.group(1).strip(" .")}
    words = [w for w in re.findall(r"[a-z0-9]+", e.norm)
             if w not in _STOP and not (_WORDS.get(w, set()) & {"search", "document", "show", "mine"})]
    return {"q": " ".join(words[:4])} if words else {}


def _import(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    batch = next((a.get("batch_id") for a in e.attachments if a.get("kind") == "table"), None)
    args: dict[str, Any] = {"batch_id": batch} if batch else {}
    for concept, kind in (("invoice", "invoices"), ("expense", "expenses"), ("supplier", "suppliers"),
                          ("customer", "customers"), ("budget", "budgets"), ("po", "purchase_orders"),
                          ("employee", "employees")):
        if concept in c:
            args["record_type"] = kind
            break
    return args


def _document(e: Entities, c: set[str], today: date) -> dict[str, Any]:
    document = next((a.get("document_id") for a in e.attachments if a.get("kind") == "document"), None)
    return {"document_id": document} if document else {}


NOT_EMPLOYEE_LIST = {"leave", "away", "join", "headcount", "attendance", "budget", "spend", "performance",
                     "task", "revenue", "recruitment", "payroll", "allocation", "onboarding", "integration",
                     "approval", "approve", "workflow", "project", "document", "help"}
RULES: list[Rule] = [
    # ---------------------------------------------------------------------------------------- finance
    Rule("finance.list_invoices", [{"invoice", "receivable", "payable"}], _invoices,
         boost={"outstanding", "overdue", "show", "paid"},
         block={"create", "ageing", "void", "report", "import", "workflow", "delivery", "pay", "send", "approve",
                "has:document_file", "has:table_file"}),
    Rule("finance.ageing", [{"ageing"}], _ageing, boost={"receivable", "payable", "report"}, bias=0.6),
    Rule("finance.ageing", [{"owes"}], _ageing, block={"has:customers", "has:suppliers"}, bias=1.0),
    Rule("finance.ageing", [{"ageing"}, {"outstanding", "overdue", "receivable", "payable", "invoice"}], _ageing,
         bias=0.3),
    Rule("finance.budget_vs_actual", [{"budget"}], _budget, boost={"actual", "compare", "spend"},
         block={"recruitment", "change", "affect", "import", "document", "search"}),
    Rule("finance.financial_report", [{"report"}, {"financial", "revenue"}], _period_args, boost={"prepare"},
         block={"operational", "attendance", "workflow"}),
    Rule("finance.overview", [{"revenue"}], _period_args, boost={"show", "spend"},
         block={"headcount", "employee", "report", "growth", "customer"}),
    Rule("finance.overview", [{"financial"}], _period_args, boost={"show", "status"},
         block={"report", "workflow", "headcount", "employee", "document", "knowledge", "budget"}, bias=0.2),
    Rule("finance.department_spending", [{"spend"}, {"deptword"}], _period_args,
         block={"budget", "recruitment", "procurement", "performance", "payroll"}),
    Rule("finance.trial_balance", [{"ledger"}], _period_args, bias=0.6),
    Rule("finance.list_expenses", [{"expense"}], _expenses, boost={"show", "mine", "pending"},
         block={"create", "submit", "workflow", "import", "revenue", "approve", "reject", "has:amount"}),
    Rule("finance.record_expense", [{"expense"}, {"create", "submit"}], _record_expense,
         block={"workflow", "import"}),
    Rule("finance.record_expense", [{"create", "submit"}, {"has:amount"}, {"has:category"}], _record_expense,
         block={"invoice", "po", "requisition", "budget", "task", "leave", "order", "workflow", "quotation",
                "has:items"}, bias=-0.6),
    Rule("finance.create_invoice", [{"invoice"}, {"create"}], _create_invoice,
         block={"import", "file", "document", "pay", "has:document_file", "paidstate", "paid"}),
    # "bill <customer> <amount>": the verb is the instruction
    Rule("finance.create_invoice", [{"invoice"}, {"has:amount"}, {"has:customers", "has:suppliers"}],
         _create_invoice, block={"import", "file", "document", "pay", "paidstate", "paid", "has:invoice_ref"},
         act="do"),
    Rule("finance.update_invoice_status", [{"invoice"}, {"void", "send"}, {"has:invoice_ref"}], _invoice_action,
         block={"pending", "approve"}),
    Rule("finance.record_payment", [{"pay"}, {"invoice", "has:invoice_ref"}], _payment, bias=0.4,
         block={"show", "report"}),
    Rule("finance.record_payment", [{"paidstate", "paid"}, {"has:invoice_ref"}], _payment, bias=0.6, act="do"),
    Rule("finance.set_budget", [{"budget"}, {"change", "create"}, {"has:amount"}], _set_budget, bias=-0.2),
    # ---------------------------------------------------------------------------------------- HR
    Rule("hr.on_leave", [{"leave", "away"}, {"away", "now", "employee", "who"}], _on_leave, boost={"show"},
         block={"ask", "balance", "pending", "create", "workflow", "attendance", "approval", "approve", "status",
                "revenue", "task", "project"}),
    Rule("hr.attendance_report", [{"attendance"}], _attendance, boost={"report", "prepare"}, bias=0.6),
    Rule("hr.new_joiners", [{"join"}], _period_args, boost={"employee", "headcount", "show"},
         block={"onboarding", "revenue", "workflow", "project", "requisition", "po", "task"}, bias=0.5),
    Rule("hr.headcount", [{"headcount"}], _none, boost={"deptword"}, block={"join", "revenue", "leave"}, bias=0.3),
    Rule("hr.employee_lookup", [{"whois", "employee", "show", "who"}, {"has:employees"}], _employee,
         block={"leave", "task", "project", "workflow", "approval", "approve", "away"}, bias=-0.5),
    Rule("hr.list_employees", [{"employee"}, {"has:departments"}], _employees, boost={"show"},
         block=NOT_EMPLOYEE_LIST, bias=-0.5),
    Rule("hr.list_employees", [{"employee"}, {"show"}], _employees, block=NOT_EMPLOYEE_LIST, bias=-0.3),
    Rule("hr.request_leave", [{"leave"}, {"ask", "create", "submit"}], _leave_request, boost={"has:dates"},
         block={"pending", "balance", "status", "workflow", "employee", "approve", "reject"}),
    Rule("hr.request_leave", [{"leave"}, {"has:dates"}], _leave_request,
         block={"pending", "balance", "status", "workflow", "away", "employee", "approve", "reject", "show"},
         bias=-0.3),
    Rule("hr.leave_balance", [{"leave"}, {"balance"}], _none, bias=0.3),
    Rule("hr.list_leave", [{"leave"}, {"pending", "approval"}], _leave_list,
         block={"status", "workflow", "approve", "reject", "has:records"}, bias=0.3),
    Rule("hr.list_leave", [{"leavelist"}], _leave_list,
         block={"create", "has:dates", "approve", "reject", "has:records", "workflow"}, bias=1.4),
    Rule("hr.list_leave", [{"leave"}, {"mine"}, {"show"}], _leave_list,
         block={"balance", "status", "workflow", "create", "has:dates", "approve", "away", "employee"},
         bias=-0.5),
    Rule("hr.payroll_summary", [{"payroll"}], _strong_period_args, boost={"report", "show", "deptword"},
         block={"has:employees"}, bias=0.5),
    Rule("hr.my_payslips", [{"payslip"}], _none, bias=0.7),
    Rule("hr.recruitment_pipeline", [{"recruitment"}], _none, boost={"pipeline", "status", "show"},
         block={"budget", "spend", "affect", "workflow"}, bias=0.3),
    Rule("hr.onboarding_status", [{"onboarding"}], _none, boost={"task", "overdue", "join", "employee", "delayed"},
         block={"workflow", "run"}, bias=0.5),
    # ---------------------------------------------------------------------------------------- procurement
    Rule("procurement.compare_quotations", [{"quotation"}, {"compare"}], _compare, bias=0.3),
    Rule("procurement.list_quotations", [{"quotation"}], _quotations, boost={"show"},
         block={"compare", "create", "po", "order"}),
    Rule("procurement.create_requisition", [{"requisition"}, {"create", "prepare"}], _requisition,
         block={"submit", "status", "workflow", "has:purchase_requisition"}),
    Rule("procurement.create_requisition", [{"order", "prepare", "ask"}, {"has:items"}], _requisition,
         block={"po", "quotation", "requisition", "status", "show", "compare", "leave", "expense", "supplier",
                "has:suppliers"}, bias=-0.7),
    Rule("procurement.create_requisition", [{"requisition"}, {"has:items", "has:quantity"}], _requisition,
         block={"submit", "status", "workflow", "has:purchase_requisition", "show", "pending"}, bias=-0.2),
    # an instruction to get a number of things, even if the thing is not in the catalogue (the tool then asks)
    Rule("procurement.create_requisition", [{"order", "ask"}, {"has:quantity"}], _requisition,
         block={"po", "quotation", "leave", "expense", "supplier", "has:suppliers", "has:items", "task"},
         bias=-0.9, act="do"),
    Rule("procurement.submit_requisition", [{"requisition"}, {"submit", "send"}], _req_ref, bias=0.3,
         block={"create"}),
    Rule("procurement.list_requisitions", [{"requisition"}], _req_list, boost={"show", "pending", "mine"},
         block={"create", "submit", "status", "approve", "reject", "has:purchase_requisition", "has:items"}),
    Rule("procurement.list_purchase_orders", [{"po"}], _orders, boost={"show", "pending", "outstanding"},
         block={"create", "issue", "status", "approve", "reject", "has:purchase_order", "has:quotation"}),
    Rule("procurement.create_purchase_order", [{"po"}, {"create", "prepare"}], _create_order,
         block={"has:purchase_order"}),
    Rule("procurement.create_purchase_order", [{"order"}, {"has:purchase_requisition", "has:quotation"}],
         _create_order, block={"status", "submit"}, bias=0.6),
    Rule("procurement.create_purchase_order", [{"order"}, {"has:items"}, {"has:suppliers", "supplier"}],
         _create_order, block={"status", "show", "requisition"}, bias=0.3),
    Rule("procurement.issue_purchase_order", [{"po", "order"}, {"issue"}, {"has:purchase_order"}], _order_ref,
         bias=0.3),
    Rule("procurement.supplier_profile", [{"supplier", "performance", "whois", "status", "show"},
                                          {"has:suppliers"}], _supplier,
         block={"delivery", "invoice", "quotation", "po", "workflow", "document", "search", "create", "order",
                "knowledge", "spend", "remind", "task", "import", "reliable", "why", "payable", "outstanding"},
         bias=-0.5),
    Rule("procurement.supplier_performance", [{"supplier"}, {"performance", "compare", "reliable"}], _none,
         block={"delivery", "quotation", "has:suppliers", "workflow", "spend"}),
    Rule("procurement.supplier_performance", [{"supplier"}, {"performance", "reliable"}, {"compare"}], _none,
         block={"quotation", "has:suppliers", "workflow", "overdue", "delayed"}, bias=0.2),
    # reliability is about delivery behaviour, whether one supplier is named or all are meant
    Rule("procurement.supplier_performance", [{"supplier", "has:suppliers"}, {"reliable"}], _none,
         block={"quotation", "workflow", "invoice", "payable", "outstanding"}, bias=0.3),
    Rule("procurement.list_suppliers", [{"supplier"}], _suppliers, boost={"show"},
         block={"performance", "delivery", "invoice", "quotation", "workflow", "compare", "has:suppliers", "spend",
                "overdue", "delayed", "po", "order", "task", "import", "create", "reliable", "payable",
                "receivable", "outstanding", "risk", "why", "ranked", "procurement"}, bias=-0.1),
    Rule("procurement.overdue_deliveries", [{"delivery"}, {"overdue", "delayed", "outstanding", "pending"}],
         _supplier,
         block={"invoice", "kpi", "payable"}),
    Rule("procurement.spend_analysis", [{"procurement"}, {"spend"}], _period_args),
    Rule("procurement.spend_analysis", [{"spend"}, {"supplier"}], _period_args,
         block={"delivery", "invoice", "has:suppliers"}),
    # ---------------------------------------------------------------------------------------- operations, projects
    Rule("operations.delayed_projects", [{"project"}, {"delayed", "overdue"}], _none, bias=0.3,
         block={"has:projects"}),
    Rule("operations.bottlenecks", [{"bottleneck"}], _none, boost={"operational", "now", "employee"},
         block={"task", "workflow"}, bias=0.6),
    Rule("operations.weekly_report", [{"report", "status"}, {"operational"}], _none, boost={"prepare"},
         block={"kpi", "has:projects"}, bias=0.2),
    Rule("operations.kpis", [{"kpi"}], _none, boost={"operational"}, bias=0.6),
    Rule("projects.status", [{"status", "show", "project", "performance", "delayed"}, {"has:projects"}], _project,
         block={"task", "workflow", "document", "search", "create", "remind"}, bias=-0.5),
    Rule("projects.status", [{"project"}], _project, boost={"show", "status"},
         block={"delayed", "task", "overdue", "allocation", "document", "has:projects", "create"}, bias=-0.1),
    Rule("projects.tasks_due", [{"task"}], _tasks, boost={"mine", "show", "overdue", "outstanding"},
         block={"create", "remind", "bottleneck", "onboarding"}),
    Rule("projects.create_task", [{"task"}, {"create", "remind"}], _create_task),
    Rule("projects.create_task", [{"remind"}], _create_task, bias=1.0),
    Rule("projects.resource_allocation", [{"allocation"}], _none, boost={"project", "employee"}, bias=0.5),
    # ---------------------------------------------------------------------------------------- sales
    Rule("sales.pipeline", [{"pipeline"}], _none, boost={"show"}, block={"recruitment"}, bias=0.4),
    Rule("sales.customer_summary", [{"customer", "whois", "show", "outstanding", "receivable", "status"},
                                    {"has:customers"}], _customer,
         block={"invoice", "create", "pay", "delivery", "document", "search", "project", "import"}, bias=-0.5),
    Rule("sales.customer_summary", [{"customer"}], _customer, boost={"show", "compare", "revenue"},
         block={"invoice", "create", "import", "has:customers"}, bias=0.1),
    # ---------------------------------------------------------------------------------------- cross-department
    Rule("cross.recruitment_vs_budget", [{"recruitment"}, {"budget", "spend"}], _quarter, boost={"affect"},
         bias=0.6),
    Rule("cross.headcount_vs_revenue", [{"headcount", "employee"}, {"revenue"}], _none,
         boost={"growth", "compare"}, bias=0.6),
    Rule("cross.supplier_risk", [{"supplier"}, {"delivery"}, {"invoice", "outstanding", "payable"}], _none,
         bias=0.4),
    Rule("cross.supplier_risk", [{"supplier"}, {"delayed"}, {"outstanding", "payable", "invoice"}],
         _none, bias=0.2),
    Rule("cross.supplier_risk", [{"supplier"}, {"risk"}], _none, block={"has:suppliers"}, bias=0.5),
    Rule("cross.department_scorecards", [{"deptword"}, {"performance", "compare"}], _none,
         block={"spend", "budget"}),
    # ---------------------------------------------------------------------------------------- approvals
    Rule("approvals.my_queue", [{"approval", "approve"}, {"mine", "pending", "show"}], _none,
         block={"po", "requisition", "leave", "expense", "workflow", "status", "reject", "has:records"}),
    Rule("approvals.decide", [{"approve", "reject"}, {"has:records"}], _decision, bias=0.9),
    Rule("approvals.request_status", [{"status"}, {"has:records"}], _reference, bias=0.6,
         block={"approve", "reject", "run"}),
    Rule("approvals.request_status", [{"approval"}, {"has:records"}], _reference,
         block={"approve", "reject", "create", "issue", "submit", "order", "run"}, bias=0.1),
    Rule("approvals.request_status", [{"status"}, {"mine"}, {"requisition", "leave", "expense", "approval", "po"}],
         _reference, block={"create"}),
    # ---------------------------------------------------------------------------------------- platform
    Rule("integrations.status", [{"integration"}], _none, boost={"status", "show"}, block={"workflow", "import"},
         bias=0.4),
    Rule("integrations.import_file", [{"import"}, {"file", "invoice", "expense", "employee", "supplier",
                                                   "customer", "budget", "has:table_file"}], _import, bias=0.4,
         block={"has:document_file"}),
    Rule("integrations.import_file", [{"has:table_file"}], _import, bias=0.9),
    Rule("documents.process_invoice", [{"has:document_file"}], _document, bias=0.9),
    Rule("workflows.run", [{"workflow"}, {"run"}], _workflow, block={"history"}, bias=0.5),
    Rule("workflows.status", [{"workflow"}, {"history"}], _none, bias=0.5),
    Rule("workflows.status", [{"workflow"}], _none, boost={"show", "status", "failure", "pending"}, block={"run"},
         bias=0.3),
    Rule("platform.attention", [{"attention"}], _none, bias=0.6),
    Rule("platform.capabilities", [{"help"}], _none, bias=0.6),
    Rule("knowledge.ask", [{"knowledge"}], _question, block={"budget", "approval", "approve", "has:records"},
         bias=0.7),
    # "why ..." asks for reasons, which records cannot give; the knowledge layer is the only place that may know
    Rule("knowledge.ask", [{"why"}], _question, block={"has:records"}, bias=1.2),
    Rule("documents.search", [{"document"}, {"search", "show"}], _search,
         block={"invoice", "create", "has:document_file"}),
]


def _entity_words(e: Entities) -> set[str]:
    """Words of the request that belong to recognised names, items or categories."""
    words: set[str] = set()
    for kind in ("employees", "suppliers", "customers", "projects", "departments"):
        for row in getattr(e, kind):
            words.update(re.findall(r"[a-z0-9]+", fold_name(row["name"])))
    for item, _ in e.item_quantities:
        words.update(item["keywords"].lower().split())
        words.update(item["name"].lower().split())
    for names in CATEGORY_WORDS.values():
        for name in names:
            words.update(name.split())
    words.update({"human", "resources", "turin", "munich", "lisbon", "team"})
    return words


#: How far the best candidate must be ahead of the next one. Closer than this and the request is ambiguous.
MARGIN = 0.3
#: Words that fit many requests. A match that rests on one of them alone is not acted on.
WEAK_TERMS = {"account", "accounts", "team", "teams", "people", "person", "everyone", "open", "due", "late",
              "doing", "summary", "statement", "cost", "costs", "status", "progress", "money", "best", "new"}


#: Concepts that say how to answer, not what about. They never count as the subject of a request.
GENERIC_CONCEPTS = {"show", "mine", "now", "who", "whois", "prepare", "create", "ask", "status", "compare",
                    "report", "ranked", "pending", "change", "submit", "send", "run", "growth", "affect",
                    "deptword"}


def _assign(need: list[set[str]], evidence: list[Evidence]) -> list[Evidence] | None:
    """One piece of evidence per required group, no two resting on the same words; ``None`` if impossible.

    Evidence found by exact wording is preferred over a typo-tolerant match.
    """
    def search(index: int, used: frozenset[int], picked: list[Evidence]) -> list[Evidence] | None:
        if index == len(need):
            return picked
        options = [item for item in evidence if item.concept in need[index] and not (item.tokens & used)]
        for item in sorted(options, key=lambda option: option.fuzzy):
            found = search(index + 1, used | item.tokens, [*picked, item])
            if found is not None:
                return found
        return None

    return search(0, frozenset(), [])


def _name_words(e: Entities) -> set[str]:
    """Words of the request that are part of a recognised supplier, customer or project name, or of a department name
    that is followed by "department" or "team" ("the Operations department" is not about operations)."""
    present = re.findall(r"[a-z0-9]+", e.norm)
    words: set[str] = set()
    for kind in ("suppliers", "customers", "projects"):
        for row in getattr(e, kind):
            words.update(w for w in re.findall(r"[a-z0-9]+", fold_name(row["name"])) if w in present)
    for row in e.departments:
        for word in re.findall(r"[a-z0-9]+", fold_name(row["name"])):
            if re.search(rf"\b{word} (?:department|dept|team)\b", e.norm):
                words.add(word)
    return words - {"group", "systems", "project", "projects", "team"}


def _entity_evidence(e: Entities) -> list[Evidence]:
    """Pseudo-concepts from the entity extractor as evidence (each on a position of its own)."""
    return [Evidence(concept, frozenset({-1 - index}), False, concept)
            for index, concept in enumerate(sorted(entity_concepts(e)))]


@dataclass
class Candidate:
    intent: str
    score: float
    rule: Rule
    picked: list[Evidence]
    boosts: int


def candidates(e: Entities) -> tuple[list[Candidate], dict[str, Any]]:
    """Every intent whose rule fits the request, best first, plus what was understood about the request."""
    evidence, unknown, tokens = scan(e.norm)
    names = _name_words(e)
    evidence = [item for item in evidence
                if not (len(item.tokens) == 1 and tokens[next(iter(item.tokens))].strip("'-") in names)]
    evidence += _entity_evidence(e)
    act, head = speech_act(e.norm, e.text)
    entity = {item.concept for item in evidence if item.concept.startswith("has:")}
    if act == "ask" and head in ("get", "find") and "has:quantity" in entity:
        act = "do"  # "get me 4 keyboards" asks for things, not for a list
    elif act is None and not is_instruction(e.norm) and not e.attachments:
        act = "ask"  # a bare noun phrase ("failed workflow runs") names something to look at
    elif act is None and any(m.group(1) in DO_HEADS for m in _LATER_VERB.finditer(e.norm)):
        act = "do"  # "... was paid yesterday, record it"
    if act == "ask":
        evidence = [item for item in evidence if item.concept not in ACTION_CONCEPTS]
    found = {item.concept for item in evidence}
    # In an instruction the first thing named after the verb is its object: "create a task to check the invoices"
    # is about a task. Rules built on that object are preferred.
    focus = None
    if act == "do":
        things = [item for item in evidence if item.tokens and min(item.tokens) >= 0
                  and item.concept not in GENERIC_CONCEPTS and item.concept not in ACTION_CONCEPTS]
        focus = min(things, key=lambda item: min(item.tokens)).concept if things else None
    best: dict[str, Candidate] = {}
    for rule in RULES:
        if act == "ask" and rule.intent in WRITE_INTENTS:
            continue  # a question never becomes an instruction to change something
        if act == "do" and rule.intent not in WRITE_INTENTS and rule.intent not in REPORT_INTENTS:
            continue  # an instruction is never answered with an unrelated list
        if rule.act is not None and rule.act != act:
            continue
        if rule.block & found:
            continue
        picked = _assign(rule.need, evidence)
        if picked is None:
            continue
        boosts = min(len(rule.boost & (found - {item.concept for item in picked})), 2)
        score = len(rule.need) + 0.35 * boosts + rule.bias - 0.4 * sum(1 for item in picked if item.fuzzy)
        if focus is not None and any(item.concept == focus for item in picked):
            score += 0.35
        if rule.intent not in best or score > best[rule.intent].score:
            best[rule.intent] = Candidate(rule.intent, score, rule, picked, boosts)
    ranked = sorted(best.values(), key=lambda item: -item.score)
    head_known = (not head or head in ASK_HEADS or head in DO_HEADS or head in _FUNCTION or head not in unknown)
    return ranked, {"act": act, "head": head, "head_known": head_known, "unknown": unknown, "found": found,
                    "tokens": tokens}


def recognise(e: Entities, today: date) -> Match | None:
    """The best-matching intent with a confidence, or ``None`` when no rule applies at all.

    The confidence is lowered, usually below the threshold for acting, when the request is an instruction the agent
    has no tool for, when a second intent fits almost as well, when the match rests on a single vague word, when the
    verb of an instruction was not understood, or when most of the request was not understood.
    """
    ranked, info = candidates(e)
    if not ranked:
        return None
    top = ranked[0]
    confidence = min(0.97, 0.45 + 0.2 * top.score)
    reasons: list[str] = []
    if info["act"] == "unsupported":
        confidence *= 0.4
        reasons.append(f"'{info['head']}' is not something the agent can do")
    margin = top.score - ranked[1].score if len(ranked) > 1 else None
    if margin is not None and margin < MARGIN:
        confidence *= 0.62  # two different intents fit about equally well: do not guess
        reasons.append(f"{ranked[1].intent} fits almost as well")
    if "nocando" in info["found"]:
        confidence *= 0.4
        reasons.append("the request is about something no tool does")
    if top.intent in WRITE_INTENTS and _BULK.search(_plain(e.norm)):
        confidence *= 0.5
        reasons.append("changes to many records at once are not supported")
    vague = [item for item in top.picked
             if item.term in WEAK_TERMS or item.concept in GENERIC_CONCEPTS - {"deptword"}]
    if len(vague) == len(top.picked) and not top.boosts:
        confidence *= 0.6
        reasons.append("the match rests on vague words only")
    names = _entity_words(e)
    foreign = [w for w in info["unknown"] if w not in names and stem(w) not in names]
    subject = [item for item in top.picked if not item.concept.startswith("has:")
               and item.concept not in GENERIC_CONCEPTS]
    if not subject and len(top.picked) > 1:
        # A profile rule ("show" + a name) only fits when the request is about nothing else.
        explained = set().union(*top.rule.need) | top.rule.boost | GENERIC_CONCEPTS
        extra = sorted(c for c in info["found"] if not c.startswith("has:") and c not in explained)
        if len(extra) + len(foreign) >= 2:
            confidence *= 0.7
            reasons.append("the request is about more than the named record")
    if len(top.rule.need) == 1 and not top.picked[0].concept.startswith("has:"):
        # A one-word rule ("customers" -> customer summary) must account for what else the request talks about.
        explained = set().union(*top.rule.need) | top.rule.boost | GENERIC_CONCEPTS
        extra = sorted(c for c in info["found"] if not c.startswith("has:") and c not in explained)
        if len(extra) >= 2:
            confidence *= 0.7
            reasons.append("the request also talks about " + ", ".join(extra[:3]))
    free_text = top.intent in FREE_TEXT
    if not info["head_known"] and info["head"] in foreign and not free_text and len(top.rule.need) + top.boosts < 2:
        confidence *= 0.6
        reasons.append(f"the verb '{info['head']}' was not understood")
    if not free_text:
        # Words that were not understood lower the confidence: a request that is mostly foreign is not guessed at.
        share = len(foreign) / (len(info["tokens"]) or 1)
        if len(foreign) >= 2 and share >= 0.4:
            confidence *= 0.6
            reasons.append("most of the request was not understood")
        elif len(foreign) >= 2 and share >= 0.25:
            confidence *= 0.85
    return Match(intent=top.intent, confidence=round(confidence, 2), args=top.rule.args(e, info["found"], today),
                 score=top.score, alternatives=[item.intent for item in ranked[1:4]], act=info["act"],
                 margin=None if margin is None else round(margin, 2), doubts=reasons)


_SPLIT = re.compile(r"\s*(?:;|\band then\b|\bthen\b|\band also\b|\balso\b|\bas well as\b|"
                    r"\band\b(?=\s+(?:show|list|tell|give|create|prepare|compare|what|which|who|how|identify|"
                    r"generate|raise|record|request|find|check|run)\b))\s*", re.IGNORECASE)


def split_request(text: str) -> list[str]:
    """Split a multi-part request ("... and show ...") into its parts. A single request stays whole."""
    parts = [part.strip(" .") for part in _SPLIT.split(text) if part and part.strip(" .")]
    return parts if 1 < len(parts) <= 3 and all(len(part.split()) >= 2 for part in parts) else [text]
