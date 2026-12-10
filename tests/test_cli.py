"""Command line, generated documentation, the router development set and the sample import files."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from enterpriseos import __version__
from enterpriseos.agent import router_eval
from enterpriseos.agent.tools import registry
from enterpriseos.cli import app as cli
from enterpriseos.core import Core

from .conftest import REPO

runner = CliRunner()
Login = Callable[[str], TestClient]


def test_version_and_help() -> None:
    assert runner.invoke(cli, ["version"]).output.strip() == __version__
    listing = runner.invoke(cli, ["--help"]).output
    for command in ("serve", "reset-demo", "demo", "eval", "docs", "version"):
        assert command in listing


def test_demo_runs_offline_and_can_be_recorded(tmp_path: Path) -> None:
    target = tmp_path / "demo.svg"
    result = runner.invoke(cli, ["demo", "--record", str(target)])
    assert result.exit_code == 0, result.output
    assert "6 people are on leave today" in result.output and "Audit chain" in result.output
    assert "intact" in result.output and "I cannot do that for you" in result.output
    svg = target.read_text(encoding="utf-8")
    assert svg.startswith("<svg") and "Rich" not in svg.split("<style>")[0]


def test_reset_demo_command(tmp_path: Path) -> None:
    home = tmp_path / "data"
    result = runner.invoke(cli, ["reset-demo", "--home", str(home), "--yes"])
    assert result.exit_code == 0, result.output
    assert "120 active employees" in " ".join(result.output.split()) and (home / "enterpriseos.db").is_file()
    refused = runner.invoke(cli, ["reset-demo", "--home", str(home)], input="n\n")
    assert refused.exit_code == 1


# ---------------------------------------------------------------------------------------------- documentation
def test_api_reference_names_every_route_with_its_permission(ro_app: FastAPI) -> None:
    text = (REPO / "docs" / "API.md").read_text(encoding="utf-8")
    missing = []
    for path, operations in ro_app.openapi()["paths"].items():
        for method, operation in operations.items():
            permission = operation.get("x-permission", "signed in")
            row = f"| {method.upper()} | `{path}` | {permission.replace('|', chr(92) + '|')} |"
            if row not in text or f"#### {method.upper()} `{path}`" not in text:
                missing.append(f"{method.upper()} {path}")
    assert missing == [], "docs/API.md is out of date: run `enterpriseos docs`"
    assert all(operation.get("x-permission") for operations in ro_app.openapi()["paths"].values()
               for operation in operations.values()), "every route declares the permission it needs"


def test_agent_reference_names_every_tool() -> None:
    text = (REPO / "docs" / "AGENT.md").read_text(encoding="utf-8")
    for tool in registry.all_tools():
        assert f"### `{tool.name}`: {tool.title}" in text, f"docs/AGENT.md is out of date: {tool.name}"
        assert tool.examples and all(example in text for example in tool.examples), tool.name
    for block in ("kpis", "table", "chart", "comparison", "record", "report", "notice", "action_preview",
                  "approval_status", "question"):
        assert f"| `{block}` |" in text
    assert len(registry.all_tools()) >= 45


def test_docs_command_writes_both_files(tmp_path: Path) -> None:
    result = runner.invoke(cli, ["docs", "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "API.md").read_text(encoding="utf-8").startswith("# EnterpriseOS API reference")
    assert "## Tools (" in (tmp_path / "AGENT.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------- router set
def test_router_development_set_matches_the_published_result(ro_core: Core) -> None:
    cases = router_eval.load(REPO / "evals" / "router_dev.jsonl")
    assert len(cases) >= 150 and sum(1 for c in cases if c["intent"] is None) >= 5
    result = router_eval.evaluate(cases, ro_core)
    published = json.loads((REPO / "evals" / "results" / "router_dev.json").read_text(encoding="utf-8"))
    assert (result["cases"], result["correct"]) == (published["cases"], published["correct"]), \
        "evals/results is out of date: run `enterpriseos eval router`"
    assert [e["text"] for e in result["errors"]] == [e["text"] for e in published["errors"]]
    assert result["in_scope"]["accuracy"] >= 0.95 and result["out_of_scope"]["accuracy"] == 1.0
    assert result["intents_covered"] >= 60


def test_every_advertised_example_is_recognised(ro_core: Core) -> None:
    cases = [{"text": example, "intent": tool.name} for tool in registry.all_tools() for example in tool.examples
             if tool.name != "documents.process_invoice"]  # those need an attached document
    result = router_eval.evaluate(cases, ro_core)
    assert [(e["text"], e["predicted"]) for e in result["errors"]] == []


def test_eval_command(tmp_path: Path) -> None:
    result = runner.invoke(cli, ["eval", "router", "--file", str(REPO / "evals" / "router_dev.jsonl"),
                                 "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "Development set" in result.output and (tmp_path / "router_dev.md").is_file()


# ---------------------------------------------------------------------------------------------- sample files
@pytest.mark.parametrize(("name", "user", "record_type", "valid", "errors", "duplicates"), [
    ("suppliers.csv", "procurement", "suppliers", 3, 1, 1),
    ("expenses.csv", "finance", "expenses", 4, 2, 0),
    ("employees.csv", "hr", "employees", 3, 1, 0),
    ("budgets.csv", "finance", "budgets", 3, 0, 0),
    ("invoices.xlsx", "finance", "invoices", 5, 2, 0),
])
def test_sample_files_import_as_documented(name: str, user: str, record_type: str, valid: int, errors: int,
                                           duplicates: int, login: Login) -> None:
    client = login(user)
    content = (REPO / "examples" / name).read_bytes()
    batch = client.post("/api/imports", files={"file": (name, content, "application/octet-stream")}).json()
    assert batch["record_type"] == record_type, batch
    preview = client.post(f"/api/imports/{batch['id']}/preview", json={}).json()
    assert (preview["valid_rows"], preview["error_rows"], preview["duplicate_rows"]) == (valid, errors, duplicates), \
        preview["errors"]
    done = client.post(f"/api/imports/{batch['id']}/commit", json={}).json()
    assert done["created"] == valid, done
    if record_type != "budgets":
        undone = client.post(f"/api/imports/{batch['id']}/undo")
        assert undone.status_code in (200, 409), undone.text


def test_sample_invoice_document_is_read_by_the_agent(login: Login, core: Core) -> None:
    finance = login("finance")
    content = (REPO / "examples" / "supplier-invoice.txt").read_bytes()
    attachment = finance.post("/api/agent/attachments",
                              files={"file": ("supplier-invoice.txt", content, "text/plain")}).json()
    assert attachment["kind"] == "document" and attachment["detected"]["doc_type"] == "invoice"
    preview = finance.post("/api/agent/ask", params={"stream": "false"}, json={
        "text": "Process the attached invoice", "attachment_ids": [attachment["id"]]}).json()["run"]
    assert preview["intent"] == "documents.process_invoice" and preview["status"] == "awaiting_confirmation"
    done = finance.post(f"/api/agent/runs/{preview['id']}/confirm",
                        json={"token": preview["confirmation"]["token"]}).json()["run"]
    assert done["status"] in ("completed", "awaiting_approval"), done["reply"]
    invoice = core.db.one("SELECT * FROM invoices WHERE number = 'NC-2026-1187'")
    assert invoice["type"] == "AP" and invoice["total"] == 5856.0 and invoice["status"] == "draft"
