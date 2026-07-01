"""ClaudeSaver command-line interface."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer

from .identity import current_user
from .ingest.session_builder import build_sessions
from .ingest.transcript_reader import default_projects_dir, find_transcripts
from .report import build_report, render_html, render_markdown
from .report.render import report_to_dict

app = typer.Typer(
    help="Per-user monthly token-waste coaching for Claude Code usage.",
    no_args_is_help=True,
)


@app.callback()
def _main() -> None:
    """ClaudeSaver — analyze Claude Code transcripts for token waste."""


@app.command()
def report(
    month: Optional[str] = typer.Option(
        None, "--month", "-m", help="Month to scope to, e.g. 2026-06. Omit for all-time."
    ),
    date_from: Optional[str] = typer.Option(
        None, "--from", help="Start date (inclusive), e.g. 2026-07-01. Overrides --month."
    ),
    date_to: Optional[str] = typer.Option(
        None, "--to", help="End date (inclusive), e.g. 2026-07-25. Overrides --month."
    ),
    out: Path = typer.Option(Path("./reports"), "--out", "-o", help="Output directory."),
    projects_dir: Optional[Path] = typer.Option(
        None, "--projects-dir", help="Override the Claude Code projects directory."
    ),
    user: Optional[str] = typer.Option(None, "--user", help="Override the user label."),
    fmt: str = typer.Option("all", "--format", "-f", help="html | md | json | all"),
    lang: str = typer.Option("he", "--lang", "-l", help="Report language: he | en."),
    no_llm: bool = typer.Option(False, "--no-llm", help="Skip the LLM coaching narrative."),
) -> None:
    """Analyze transcripts and write a per-user monthly report."""
    root = projects_dir or default_projects_dir()
    files = find_transcripts(projects_dir)
    if not files:
        typer.secho(f"No transcripts found under {root}", fg=typer.colors.RED)
        raise typer.Exit(1)

    typer.echo(f"Reading {len(files)} transcript(s) from {root} …")
    sessions = build_sessions(files)
    rep = build_report(
        sessions,
        user=user or current_user(),
        month=month,
        start=date_from,
        end=date_to,
        generated_at=datetime.now(),
        enable_llm=not no_llm,
        lang=lang,
    )

    out.mkdir(parents=True, exist_ok=True)
    if date_from or date_to:
        scope = f"{date_from or 'start'}_to_{date_to or 'end'}"
    else:
        scope = month or "all"
    stem = f"claude-saver-{rep.user}-{scope}"
    wrote: list[Path] = []
    if fmt in ("html", "all"):
        p = out / f"{stem}.html"
        p.write_text(render_html(rep), encoding="utf-8")
        wrote.append(p)
    if fmt in ("md", "all"):
        p = out / f"{stem}.md"
        p.write_text(render_markdown(rep), encoding="utf-8")
        wrote.append(p)
    if fmt in ("json", "all"):
        p = out / f"{stem}.json"
        p.write_text(json.dumps(report_to_dict(rep), indent=2, default=str), encoding="utf-8")
        wrote.append(p)

    typer.secho(
        f"\nSessions: {rep.session_count}  ·  cost: ${rep.total_cost_usd:,.2f}  ·  "
        f"potential savings: ${rep.total_potential_savings_usd:,.2f} ({rep.savings_pct:.0f}%)",
        fg=typer.colors.GREEN,
    )
    if rep.reworks:
        typer.secho(f"Abandoned/rebuilt work threads: {len(rep.reworks)}", fg=typer.colors.YELLOW)
    for p in wrote:
        typer.echo(f"  wrote {p}")


if __name__ == "__main__":
    app()
