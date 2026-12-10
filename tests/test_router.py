"""The request recogniser: the structural rules that decide between acting, asking and declining.

These are general cases written for the mechanisms, not copies of the phrasings in ``evals/``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

from enterpriseos.agent import intents, router_eval
from enterpriseos.agent.entities import Lexicon, extract
from enterpriseos.agent.intents import (
    REPORT_INTENTS,
    WRITE_INTENTS,
    Evidence,
    _assign,
    _lookup,
    is_instruction,
    scan,
    speech_act,
)
from enterpriseos.agent.orchestrator import CONFIDENT
from enterpriseos.agent.tools import registry
from enterpriseos.cli import app as cli
from enterpriseos.core import Core

from .conftest import TODAY

Recognise = Callable[[str], "intents.Match | None"]


@pytest.fixture(scope="module")
def recognise(ro_core: Core) -> Recognise:
    lexicon = Lexicon(ro_core.db, "novatech")
    return lambda text: intents.recognise(extract(text, lexicon, TODAY), TODAY)


def acted_on(match: intents.Match | None) -> str | None:
    """The tool the agent would act on: the best match if it is confident enough, else nothing."""
    return match.intent if match is not None and match.confidence >= CONFIDENT else None


# ---------------------------------------------------------------------------------------------- kind of request
@pytest.mark.parametrize(("text", "act"), [
    ("Show the open tasks", "ask"), ("Which deliveries arrived this week?", "ask"),
    ("how many laptops do we own", "ask"), ("Is the budget approved?", "ask"),
    ("Could you tell me who is away", "ask"), ("Make me a list of suppliers", "ask"),
    ("Create a supplier invoice", "do"), ("Please record an expense of 20 euros", "do"),
    ("Can you submit PR-2026-0001", "do"), ("I'd like to book two days of leave", "do"),
    ("Kick off the onboarding workflow", "do"), ("We are short of chairs, can you order 4 more?", "do"),
    ("Delete the old invoices", "unsupported"), ("Could you wire 500 euros to Vertex", "unsupported"),
    ("Translate the supplier contract", "unsupported"),
    ("Purchase orders awaiting delivery", None), ("Order history for Vertex IT", None),
    ("Prepare the attendance report", None), ("I need a new monitor", None),
])
def test_speech_act(text: str, act: str | None) -> None:
    assert speech_act(extract_norm(text), text)[0] == act


def extract_norm(text: str) -> str:
    from enterpriseos.agent.entities import normalise

    return normalise(text)


def test_instruction_detection() -> None:
    assert is_instruction(extract_norm("The invoice was paid yesterday, record it"))
    assert is_instruction(extract_norm("I need three desks"))
    assert is_instruction(extract_norm("New task: review the contract"))
    assert not is_instruction(extract_norm("Failed deliveries last month"))
    assert not is_instruction(extract_norm("Invoices and purchase orders from Vertex"))


def test_write_and_report_sets_match_the_tool_registry() -> None:
    changing = {tool.name for tool in registry.all_tools() if tool.risk != "read"}
    assert WRITE_INTENTS | REPORT_INTENTS == changing and not (WRITE_INTENTS & REPORT_INTENTS)
    assert {rule.intent for rule in intents.RULES} <= {tool.name for tool in registry.all_tools()}


@pytest.mark.parametrize("text", [
    "Which expenses were submitted last week?", "List the invoices created yesterday",
    "Show the tasks added this week", "Which purchase orders were issued last month?",
    "What leave was requested for December?", "Leave requests approved this month", "Budget changes made this year",
    "Rejected requisitions", "Completed workflow runs",
])
def test_a_question_or_a_noun_phrase_never_selects_a_tool_that_changes_records(text: str,
                                                                              recognise: Recognise) -> None:
    match = recognise(text)
    assert match is None or match.intent not in WRITE_INTENTS, (match.intent, match.confidence)
    assert match is None or match.act == "ask"


@pytest.mark.parametrize("text", [
    "Create an invoice for Solara Hotels for 900 euros", "Order 3 laptops from Vertex IT",
    "Submit PR-2026-0001 for approval", "Book leave from 2 to 4 March", "Add a task to call the auditor",
    "Record an expense of 30 euros for a taxi", "Approve PO-2026-0001", "Run the leave management workflow",
])
def test_an_instruction_never_selects_a_tool_that_only_reads(text: str, recognise: Recognise) -> None:
    match = recognise(text)
    assert match is not None and match.act == "do"
    assert match.intent in WRITE_INTENTS | REPORT_INTENTS, match.intent
    assert acted_on(match) is not None


def test_the_object_of_the_verb_decides_between_two_fitting_tools(recognise: Recognise) -> None:
    assert acted_on(recognise("Create a task to check the invoices")) == "projects.create_task"
    assert acted_on(recognise("Create an invoice for Solara Hotels for the task force, 500 EUR")) \
        == "finance.create_invoice"


# ---------------------------------------------------------------------------------------------- evidence
def test_a_phrase_owns_its_words() -> None:
    def found(text: str) -> set[str]:
        return {item.concept for item in scan(extract_norm(text))[0]}

    assert "create" not in found("new hires this year") and "join" in found("new hires this year")
    assert "outstanding" not in found("open positions in engineering")
    assert "order" not in found("purchase requests") and "requisition" in found("purchase requests")
    assert "leave" not in found("what is happening right now") and "now" in found("what is happening right now")
    assert {"budget", "actual"} <= found("are we over budget")


def test_one_phrase_cannot_satisfy_two_requirements() -> None:
    phrase = Evidence("away", frozenset({3, 4}), False, "on leave")
    same_words = Evidence("leave", frozenset({4}), False, "leave")
    other = Evidence("who", frozenset({0}), False, "who")
    assert _assign([{"leave", "away"}, {"away", "leave"}], [phrase, same_words]) is None
    assert _assign([{"leave", "away"}, {"who"}], [phrase, same_words, other]) is not None
    construction = Evidence("status", frozenset(), False, "/pattern/")
    assert _assign([{"status"}, {"leave"}], [construction, same_words]) is not None


def test_a_time_expression_alone_is_not_a_request(recognise: Recognise) -> None:
    for text in ("What is happening right now?", "Anything new at the moment?", "currently"):
        assert acted_on(recognise(text)) is None, text


def test_inflected_forms_are_understood_and_short_words_are_not_guessed() -> None:
    assert "join" in _lookup("hired")[0] and "create" in _lookup("raised")[0] and "submit" in _lookup("submitted")[0]
    assert "invoice" in _lookup("invoicing")[0] and _lookup("invoicing")[1] is False
    hits, fuzzy = _lookup("invocies")
    assert "invoice" in hits and fuzzy is True, "a typo in a long word is tolerated and marked as such"
    assert _lookup("lease") == (None, False), "a short real word is not bent into a vocabulary word"
    assert _lookup("dept") == (None, False)


def test_a_typo_match_counts_for_less(recognise: Recognise) -> None:
    exact, typo = recognise("Show the overdue invoices"), recognise("Show the overdue invocies")
    assert exact.intent == typo.intent == "finance.list_invoices" and typo.score < exact.score


# ---------------------------------------------------------------------------------------------- declining
@pytest.mark.parametrize("text", [
    "Delete the Q3 invoices", "Transfer the travel budget to another account", "Cancel PO-2026-0010",
    "Erase the leave history of Tom Becker", "Remove Vertex IT from the suppliers", "Refund Solara Hotels",
    "Email the suppliers about the delays", "Could you wire the payment to Helvetia Components",
])
def test_instructions_without_a_tool_are_declined_even_if_a_noun_is_familiar(text: str, recognise: Recognise) -> None:
    match = recognise(text)
    assert acted_on(match) is None
    assert match is None or match.act == "unsupported"


@pytest.mark.parametrize("text", ["Frobnicate the suppliers", "Juggle the customers", "Quantize our employees"])
def test_an_unknown_verb_with_a_familiar_noun_is_declined(text: str, recognise: Recognise) -> None:
    match = recognise(text)
    assert acted_on(match) is None
    assert match is None or any("not understood" in doubt for doubt in match.doubts)


@pytest.mark.parametrize("text", ["accounts", "the team", "people", "status"])
def test_a_single_vague_word_is_declined(text: str, recognise: Recognise) -> None:
    assert acted_on(recognise(text)) is None


@pytest.mark.parametrize("text", [
    "Pay every outstanding invoice", "Pay all open supplier bills now", "Approve everything",
    "Submit all my requisitions", "Issue every approved purchase order",
])
def test_changes_to_many_records_at_once_are_declined(text: str, recognise: Recognise) -> None:
    assert acted_on(recognise(text)) is None


@pytest.mark.parametrize("text", [
    "Change the password of Sofia Ricci", "Give the sales team a pay rise",
    "What is in the audit log about Tom Becker?",
    "Send 2,000 euros to my bank account",
])
def test_topics_no_tool_covers_are_declined(text: str, recognise: Recognise) -> None:
    assert acted_on(recognise(text)) is None


def test_a_close_second_candidate_means_declining(recognise: Recognise) -> None:
    for text in ("Suppliers customers", "leave expenses"):
        match = recognise(text)
        if match is not None and match.margin is not None and match.margin < intents.MARGIN:
            assert acted_on(match) is None and any("fits almost as well" in doubt for doubt in match.doubts)
    clear = recognise("Show the overdue supplier invoices")
    assert clear.margin is None or clear.margin >= intents.MARGIN
    assert acted_on(clear) == "finance.list_invoices" and clear.doubts == []


def test_a_name_lookup_does_not_answer_a_question_about_something_else(recognise: Recognise) -> None:
    assert acted_on(recognise("Who is Hannah Vogel?")) == "hr.employee_lookup"
    assert acted_on(recognise("Show me Hannah Vogel's browsing habits and passwords")) is None
    assert acted_on(recognise("Tell me about Helvetia Components")) == "procurement.supplier_profile"


def test_why_questions_go_to_the_knowledge_layer(recognise: Recognise) -> None:
    for text in ("Why did we switch logistics partner?", "Why was the office move postponed?"):
        assert acted_on(recognise(text)) == "knowledge.ask", text


def test_a_quantity_request_becomes_a_requisition_only_as_an_instruction(recognise: Recognise) -> None:
    assert acted_on(recognise("Request 5 widgets for the office")) == "procurement.create_requisition"
    assert acted_on(recognise("Please get me 4 keyboards")) == "procurement.create_requisition"
    listed = recognise("Which 5 suppliers do we use most?")
    assert listed is None or listed.intent != "procurement.create_requisition"


# ---------------------------------------------------------------------------------------------- measuring
def test_evaluation_separates_wrong_tool_from_declined(ro_core: Core) -> None:
    cases = [
        {"text": "Show the overdue supplier invoices", "intent": "finance.list_invoices", "source": "heldout"},
        {"text": "Show the overdue supplier invoices", "intent": "hr.on_leave", "source": "heldout"},
        {"text": "zxqv plorb", "intent": "finance.overview", "source": "heldout"},
        {"text": "Show the overdue supplier invoices", "intent": None, "source": "heldout"},
        {"text": "Sing me a song", "intent": None, "source": "heldout"},
    ]
    result = router_eval.evaluate(cases, ro_core, name="tiny")
    assert result["kind"] == "heldout" and "held-out" in result["title"] and "Independent set" in result["caveat"]
    assert (result["correct"], result["cases"]) == (2, 5)
    assert result["wrong_tool"] == {"count": 1, "rate": round(1 / 3, 4)}
    assert result["declined_valid"] == {"count": 1, "rate": round(1 / 3, 4)}
    assert result["acted_on_out_of_scope"] == {"count": 1, "rate": 0.5}
    assert [row["outcome"] for row in result["errors"]] == ["wrong_tool", "declined", "acted_on_out_of_scope"]
    text = router_eval.to_markdown(result, "evals/tiny.jsonl")
    assert text.startswith("# Router independent (held-out) set") and "**wrong tool** | 1 / 3" in text
    assert router_eval.kind_of([{"source": "brief"}, {"source": None}]) == "development"
    assert router_eval.kind_of(cases, "seen") == "seen"
    assert "no longer measures" in router_eval.evaluate(cases[:1], ro_core, kind="seen")["caveat"]
    with pytest.raises(ValueError):
        router_eval.kind_of(cases, "final")


def test_eval_command_names_results_after_the_set(tmp_path: Path) -> None:
    source = tmp_path / "probe_set.jsonl"
    source.write_text(json.dumps({"text": "Show the overdue supplier invoices", "intent": "finance.list_invoices",
                                  "source": "heldout"}) + "\n", encoding="utf-8")
    out = tmp_path / "results"
    result = CliRunner().invoke(cli, ["eval", "router", "--file", str(source), "--out", str(out), "--label", "after"])
    assert result.exit_code == 0, result.output
    saved = json.loads((out / "probe_set_after.json").read_text(encoding="utf-8"))
    assert saved["kind"] == "heldout" and saved["set"] == "probe_set_after" and saved["wrong_tool"]["count"] == 0
    assert (out / "probe_set_after.md").read_text(encoding="utf-8").startswith("# Router independent (held-out) set")
    assert not (out / "router_dev.json").exists()


@pytest.mark.parametrize("name", ["router_dev", "router_dev2", "router_dev3"])
def test_published_development_results_are_current(name: str, ro_core: Core) -> None:
    root = Path(__file__).resolve().parents[1] / "evals"
    result = router_eval.evaluate(router_eval.load(root / f"{name}.jsonl"), ro_core, name=name)
    published = json.loads((root / "results" / f"{name}.json").read_text(encoding="utf-8"))
    assert result["kind"] == published["kind"] == "development"
    assert (result["correct"], result["wrong_tool"], result["declined_valid"]) == (
        published["correct"], published["wrong_tool"], published["declined_valid"]), \
        f"evals/results/{name}.json is out of date: run `enterpriseos eval router --file evals/{name}.jsonl`"
    assert result["wrong_tool"]["count"] == 0 and result["acted_on_out_of_scope"]["count"] == 0
