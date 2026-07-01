"""FastAPI backend that serves report JSON to the dashboard.

Run with:  uvicorn api.main:app --reload --port 8000
The React dashboard (dashboard/, on Vite's dev server) fetches /api/report from here.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from claude_saver.identity import current_user
from claude_saver.ingest.session_builder import build_sessions
from claude_saver.ingest.transcript_reader import find_transcripts
from claude_saver.report import build_report
from claude_saver.report.render import report_to_dict

app = FastAPI(title="ClaudeSaver API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@lru_cache(maxsize=1)
def _sessions():
    # Parsing the transcripts is the expensive step — do it once per process.
    return build_sessions(find_transcripts())


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/report")
def report(
    month: str | None = None,
    start: str | None = None,
    end: str | None = None,
    llm: bool = False,
    lang: str = "he",
) -> dict:
    rep = build_report(
        _sessions(),
        user=current_user(),
        month=month,
        start=start,
        end=end,
        generated_at=datetime.now(),
        enable_llm=llm,
        lang=lang,
    )
    return report_to_dict(rep)


@app.get("/api/months")
def months() -> list[str]:
    seen = set()
    for s in _sessions():
        if s.started_at and not s.is_subagent:
            seen.add(s.started_at.strftime("%Y-%m"))
    return sorted(seen, reverse=True)


@app.get("/api/range")
def date_range() -> dict:
    """The earliest and latest session dates available, to bound the date pickers."""
    days = [
        s.started_at.date().isoformat()
        for s in _sessions()
        if s.started_at and not s.is_subagent
    ]
    if not days:
        return {"min": None, "max": None}
    return {"min": min(days), "max": max(days)}
