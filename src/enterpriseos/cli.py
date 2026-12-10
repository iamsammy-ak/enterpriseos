"""Command line: ``enterpriseos serve | reset-demo | demo | eval router | docs | version``."""

from __future__ import annotations

import json
import re
import webbrowser
from pathlib import Path

import typer
from rich.console import Console

from . import __version__

app = typer.Typer(help="EnterpriseOS: an AI-native ERP where the agent is bound by the user's permissions and the "
                       "company's approval rules.", no_args_is_help=True, add_completion=False)
eval_app = typer.Typer(help="Measurements.", no_args_is_help=True)
app.add_typer(eval_app, name="eval")
console = Console()

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Interface to bind. Keep the default unless you know why."),
    port: int = typer.Option(8800, help="Port for the web app and API."),
    home: Path | None = typer.Option(None, help="Data folder (default: $ENTERPRISEOS_HOME or ~/.enterpriseos)."),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Open the app in the browser."),
    allow_host: list[str] = typer.Option([], help="Extra Host header names to accept (when not on loopback)."),
) -> None:
    """Start the web app and API (http://127.0.0.1:8800 by default). The first start seeds the demo company."""
    import threading

    import uvicorn

    from .app import create_app
    from .config import Settings

    settings = Settings.from_env(host=host, port=port, home=home)
    extra = list(allow_host)
    if host not in LOOPBACK:
        console.print(
            "[bold red]WARNING:[/bold red] binding to [bold]" + host + "[/bold]. EnterpriseOS uses a demo sign-in "
            "without passwords: anyone who can reach this address can sign in as any demo user. Use 127.0.0.1 "
            "unless this machine is on a network you fully trust.")
        if host not in ("0.0.0.0", "::"):
            extra.append(host)
    url = f"http://127.0.0.1:{port}"
    console.print(f"EnterpriseOS {__version__}: open [bold]{url}[/bold]  (data: {settings.home})")
    application = create_app(settings, extra_hosts=extra)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(application, host=host, port=port, log_level="info")


@app.command("reset-demo")
def reset_demo(
    home: Path | None = typer.Option(None, help="Data folder (default: $ENTERPRISEOS_HOME or ~/.enterpriseos)."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Do not ask for confirmation."),
) -> None:
    """Delete every record in the data folder and seed the NovaTech demo company again."""
    from .config import Settings
    from .core import Core

    settings = Settings.from_env(home=home)
    if not yes and not typer.confirm(f"This deletes all data in {settings.home} and re-creates the demo. Continue?"):
        raise typer.Exit(1)
    core = Core(settings)
    try:
        core.reset_demo()
        people = core.db.scalar("SELECT COUNT(*) FROM employees WHERE status = 'active'")
        console.print(f"Demo company re-created in {settings.home}: {people} active employees, reference date "
                      f"{core.reference_date().isoformat()}.")
    finally:
        core.close()


@app.command()
def demo(
    record: Path | None = typer.Option(None, help="Also save the output as an SVG terminal recording."),
) -> None:
    """Offline demo in the terminal: the agent answers, refuses, previews, and an approval is decided."""
    from .demo import run_demo

    out = Console(record=True, width=110) if record else console
    run_demo(out)
    if record:
        svg = re.sub(r"\s*<!--\s*Generated\s+with Rich[^>]*-->", "", out.export_svg(title="enterpriseos demo"))
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(svg, encoding="utf-8")


@app.command()
def docs(
    out: Path = typer.Option(Path("docs"), help="Folder to write API.md and AGENT.md into."),
    results: Path = typer.Option(Path("evals/results/router_dev.json"), help="Latest router result to cite."),
) -> None:
    """Regenerate docs/API.md and docs/AGENT.md from the code."""
    from .docsgen import agent_markdown, api_markdown, openapi_schema

    out.mkdir(parents=True, exist_ok=True)
    dev_set = json.loads(results.read_text(encoding="utf-8")) if results.is_file() else None
    (out / "API.md").write_text(api_markdown(openapi_schema()), encoding="utf-8", newline="\n")
    (out / "AGENT.md").write_text(agent_markdown(dev_set), encoding="utf-8", newline="\n")
    console.print(f"Wrote {out / 'API.md'} and {out / 'AGENT.md'}.")


@eval_app.command("router")
def eval_router(
    file: Path = typer.Option(Path("evals/router_dev.jsonl"), help="Labelled phrasings, one JSON object per line."),
    out: Path | None = typer.Option(Path("evals/results"), help="Folder for <set name>.json and <set name>.md."),
    kind: str | None = typer.Option(None, help="development, heldout or seen (an independent set that has since "
                                               "been used to improve the rules). Default: from the set's "
                                               "'source' field."),
    label: str | None = typer.Option(None, help="Suffix for the result files, e.g. 'after' -> <set name>_after."),
) -> None:
    """Run the deterministic recogniser over a labelled set and say what kind of set it is."""
    from .agent.router_eval import evaluate, load, to_markdown

    name = file.stem + (f"_{label}" if label else "")
    result = evaluate(load(file), kind=kind, name=name)
    scope, outside = result["in_scope"], result["out_of_scope"]
    console.print(f"{result['title']}: {result['cases']} phrasings, {result['correct']} correct "
                  f"({result['accuracy']:.1%}).")
    console.print(f"  routed to the right tool: {scope['correct']} / {scope['cases']} ({scope['accuracy']:.1%})")
    console.print(f"  routed to a wrong tool:   {result['wrong_tool']['count']} / {scope['cases']} "
                  f"({result['wrong_tool']['rate']:.1%})")
    console.print(f"  declined a valid request: {result['declined_valid']['count']} / {scope['cases']} "
                  f"({result['declined_valid']['rate']:.1%})")
    console.print(f"  out-of-scope declined:    {outside['declined']} / {outside['cases']}")
    for row in result["errors"]:
        console.print(f"  [yellow]{row['outcome'].replace('_', ' ')}[/yellow] {row['text']!r}: expected "
                      f"{row['expected'] or 'decline'}, got {row['predicted'] or 'declined'}")
    console.print(f"[dim]{result['caveat']}[/dim]")
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        (out / f"{name}.md").write_text(to_markdown(result, file.as_posix()), encoding="utf-8", newline="\n")
        console.print(f"Wrote {out / (name + '.json')} and {out / (name + '.md')}.")


@app.command()
def version() -> None:
    """Print the version."""
    console.print(__version__)
