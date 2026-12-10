"""Measure the deterministic recogniser against a labelled set of phrasings.

Each line of a set is ``{"text": ..., "intent": <tool name or null>, "source": ...}``. ``null`` marks a request the
agent must decline. The prediction is exactly what the orchestrator would act on: the best rule if its confidence
reaches the threshold, otherwise nothing.

A set is one of three kinds, and the report says which:

* ``development``: the rules were written and tuned with these phrasings in view. The score shows coverage.
* ``heldout``: written without access to the rules and not yet used to change them. The score estimates how the
  recogniser handles wording it has not seen.
* ``seen``: an independent set that has since been used to improve the rules. Its first run was a held-out
  measurement; later runs are not.

The two ways of being wrong are counted separately because they are different failures: routing a request to the
*wrong tool* misleads the user (and, for a tool that changes records, shows a wrong action preview), while
*declining* a request the agent could have handled only costs a rephrasing.
"""

from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from ..config import Settings
from ..core import Core
from .entities import Lexicon, extract
from .intents import recognise
from .orchestrator import CONFIDENT
from .tools import registry

REFERENCE = date(2026, 11, 18)
KINDS = {
    "development": ("Router development set",
                    "Development set: the rules were tuned with these phrasings in view. It is not a held-out test."),
    "heldout": ("Router independent (held-out) set",
                "Independent set: written without access to the rules and not used to change them before this run."),
    "seen": ("Router independent set, re-run after it was used to improve the rules",
             "This set was held out for its first run only. The rules have since been changed in response to its "
             "misses, so this run no longer measures how the recogniser handles unseen wording."),
}


def load(path: Path) -> list[dict[str, Any]]:
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        case = json.loads(line)
        if "text" not in case or "intent" not in case:
            raise ValueError(f"{path.name} line {number}: each case needs 'text' and 'intent'.")
        cases.append(case)
    return cases


def kind_of(cases: list[dict[str, Any]], explicit: str | None = None) -> str:
    """The kind of a set: the explicit choice, else ``heldout`` when every case says so, else ``development``."""
    if explicit:
        if explicit not in KINDS:
            raise ValueError(f"kind must be one of: {', '.join(KINDS)}.")
        return explicit
    sources = {str(case.get("source") or "") for case in cases}
    return "heldout" if sources and all(source.startswith("heldout") for source in sources) else "development"


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def evaluate(cases: list[dict[str, Any]], core: Core | None = None, *, kind: str | None = None,
             name: str = "") -> dict[str, Any]:
    """Run every case through the recogniser. Without ``core`` a temporary seeded demo company is used."""
    kind = kind_of(cases, kind)
    own = core is None
    folder = tempfile.TemporaryDirectory(prefix="enterpriseos-eval-") if own else None
    core = core or Core(Settings(home=Path(folder.name) / "home", today=REFERENCE))  # type: ignore[union-attr]
    try:
        lexicon = Lexicon(core.db, "novatech")
        today = core.clock.today()
        known = {tool.name for tool in registry.all_tools()}
        rows = []
        for case in cases:
            expected = case["intent"]
            if expected is not None and expected not in known:
                raise ValueError(f"Unknown intent in the set: {expected}")
            match = recognise(extract(case["text"], lexicon, today), today)
            confident = match is not None and match.confidence >= CONFIDENT
            predicted = match.intent if confident and match is not None else None
            if predicted == expected:
                outcome = "correct"
            elif expected is None:
                outcome = "acted_on_out_of_scope"
            elif predicted is None:
                outcome = "declined"
            else:
                outcome = "wrong_tool"
            rows.append({"text": case["text"], "expected": expected, "predicted": predicted, "outcome": outcome,
                         "confidence": match.confidence if match else None,
                         "best_guess": match.intent if match else None, "correct": predicted == expected,
                         "doubts": match.doubts if match else [], "source": case.get("source"),
                         "note": case.get("note")})
    finally:
        if own:
            core.close()
            folder.cleanup()  # type: ignore[union-attr]
    in_scope = [r for r in rows if r["expected"] is not None]
    out_scope = [r for r in rows if r["expected"] is None]
    per_intent: dict[str, dict[str, int]] = {}
    for row in in_scope:
        entry = per_intent.setdefault(row["expected"], {"cases": 0, "correct": 0})
        entry["cases"] += 1
        entry["correct"] += int(row["correct"])
    counts = {outcome: sum(1 for r in rows if r["outcome"] == outcome)
              for outcome in ("correct", "wrong_tool", "declined", "acted_on_out_of_scope")}
    title, caveat = KINDS[kind]
    return {
        "set": name, "kind": kind, "title": title, "caveat": caveat,
        "cases": len(rows), "correct": counts["correct"], "accuracy": _rate(counts["correct"], len(rows)),
        "in_scope": {"cases": len(in_scope), "correct": sum(r["correct"] for r in in_scope),
                     "accuracy": _rate(sum(r["correct"] for r in in_scope), len(in_scope))},
        "out_of_scope": {"cases": len(out_scope), "declined": sum(r["correct"] for r in out_scope),
                         "accuracy": _rate(sum(r["correct"] for r in out_scope), len(out_scope))},
        # the two kinds of error on requests that name a capability, and acting on a request that names none
        "wrong_tool": {"count": counts["wrong_tool"], "rate": _rate(counts["wrong_tool"], len(in_scope))},
        "declined_valid": {"count": counts["declined"], "rate": _rate(counts["declined"], len(in_scope))},
        "acted_on_out_of_scope": {"count": counts["acted_on_out_of_scope"],
                                  "rate": _rate(counts["acted_on_out_of_scope"], len(out_scope))},
        "intents_covered": len(per_intent), "intents_total": len(known), "threshold": CONFIDENT,
        "reference_date": REFERENCE.isoformat(), "per_intent": per_intent,
        "errors": [r for r in rows if not r["correct"]], "engine": "deterministic rules (no language model)",
    }


def to_markdown(result: dict[str, Any], source: str) -> str:
    scope, out = result["in_scope"], result["out_of_scope"]
    wrong, declined, acted = result["wrong_tool"], result["declined_valid"], result["acted_on_out_of_scope"]
    lines = [
        f"# {result['title']}", "",
        f"Set: `{source}` ({result['cases']} phrasings; {result['intents_covered']} of {result['intents_total']} "
        "tools have at least one phrasing).", "",
        f"Engine: {result['engine']}. Confidence threshold: {result['threshold']}.", "",
        f"**{result['caveat']}**", "",
        "| Measure | Result |", "| --- | --- |",
        f"| Overall accuracy | {result['correct']} / {result['cases']} ({result['accuracy']:.1%}) |",
        f"| Requests that name a capability, routed to the right tool | {scope['correct']} / {scope['cases']} "
        f"({scope['accuracy']:.1%}) |",
        f"| ... routed to a **wrong tool** | {wrong['count']} / {scope['cases']} ({wrong['rate']:.1%}) |",
        f"| ... **declined** although a tool exists | {declined['count']} / {scope['cases']} "
        f"({declined['rate']:.1%}) |",
        f"| Out-of-scope requests declined | {out['declined']} / {out['cases']} ({out['accuracy']:.1%}) |",
        f"| Out-of-scope requests acted on | {acted['count']} / {out['cases']} ({acted['rate']:.1%}) |", ""]
    if result["errors"]:
        lines += ["## Misses", "", "| Request | Expected | Outcome | Predicted | Best guess (confidence) |",
                  "| --- | --- | --- | --- | --- |"]
        for row in result["errors"]:
            guess = f"{row['best_guess']} ({row['confidence']})" if row["best_guess"] else "none"
            lines.append(f"| {row['text']} | {row['expected'] or 'decline'} | {row['outcome'].replace('_', ' ')} | "
                         f"{row['predicted'] or 'declined'} | {guess} |")
        lines.append("")
    else:
        lines += ["No misses on this set.", ""]
    lines += ["## Per tool", "", "| Tool | Phrasings | Correct |", "| --- | --- | --- |"]
    for name in sorted(result["per_intent"]):
        entry = result["per_intent"][name]
        lines.append(f"| `{name}` | {entry['cases']} | {entry['correct']} |")
    return "\n".join(lines) + "\n"
