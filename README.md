# ClaudeSaver

**A per-user monthly coaching report that shows where a developer's Claude Code usage
wasted tokens — and how better planning would have saved them.**

ClaudeSaver reads the session transcripts Claude Code already writes to disk
(`~/.claude/projects/**/*.jsonl`), analyzes them across two layers, and produces a
report (Markdown / HTML / JSON) plus a React dashboard. It is **read-only** — it never
touches a request, a model choice, or the agent's behavior, so it can't hurt output
quality.

> Costs shown are **API-equivalent**: what the measured usage would cost at standard
> Claude API rates. (Subscription users don't pay per token, but the figure is a
> faithful measure of consumption.)

## Why this design

This is a deliberate answer to "how do you actually cut Claude Code token spend in a
company?". Two tempting approaches were rejected:

- **A proxy** in front of the API — Claude Code already provides native
  OpenTelemetry and automatic prompt caching, so a proxy would mostly reinvent those
  while sitting in the critical path of every developer (latency, a single point of
  failure, and visibility into all code + keys).
- **Automatic model routing** — downgrading "simple" calls to a cheaper model risks
  degrading output, and quality errors cause longer agent loops that *waste* tokens.

The real lever is **behavioral**: stale context, repeated reads, and especially
abandoned-and-rebuilt work. So ClaudeSaver measures and coaches instead of intervening.

## The two analysis layers

**Layer 1 — micro (deterministic, exact):** per-turn waste detectors, each reporting
wasted tokens + dollars + evidence:

| Detector | Flags |
|---|---|
| `duplicate_reads` | the same file `Read` multiple times in a session |
| `bloated_reads` | whole-file reads with no `limit`, or `cat`/`grep -r` dumps |
| `cache_busting` | mid-session model switches that re-write the prompt cache |
| `unused_cache` | cache expiring during pauses (a 1h TTL would have helped) — *estimate* |
| `stale_context` | long sessions never `/compact`-ed, dragging oversized context — *estimate* |
| `claude_md_bloat` | an oversized `CLAUDE.md` paid for on every request — *estimate* |

**Layer 2 — macro (semantic, cross-session):** the heart. It builds a small **digest**
per session, **clusters** sessions into "work threads" (by shared written/edited files +
intent similarity), and detects **rework** — a file built from scratch with `Write` in
one session and rewritten from scratch in a later one ("built it, threw it away, started
over"). An LLM then writes a short coaching narrative **over the digests only** (never
raw transcripts), so the analysis stays cheap. Without an API key it falls back to a
deterministic narrative.

## Install

```bash
python -m venv .venv && . .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -e ".[llm,api,dev]"
```

`llm` adds the Anthropic SDK (for the coaching narrative), `api` adds FastAPI/uvicorn,
`dev` adds pytest. The core CLI works without any extras.

## Usage

### CLI

```bash
claude-saver report --month 2026-06 --out ./reports          # one month
claude-saver report --out ./reports                          # all time
claude-saver report --no-llm                                 # skip the LLM narrative
```

Writes `claude-saver-<user>-<month>.{html,md,json}`. Set `ANTHROPIC_API_KEY` for an
LLM-written coaching note.

### Dashboard (FastAPI + React)

```bash
uvicorn api.main:app --port 8000          # backend
cd dashboard && npm install && npm run dev # frontend at http://localhost:5173
```

The dashboard fetches `/api/report`, `/api/months` from the backend.

## How "per-user" works

MVP analyzes the **local machine's** transcripts (one user). A company deployment would
have each developer upload transcripts to a central store and attribute by git author /
OS user — the analysis code is unchanged; only `identity.py` and the ingest source
differ.

## Honesty about estimates

Detectors marked *estimate* (`stale_context`, `claude_md_bloat`, `unused_cache`) and the
rework waste are best-effort upper bounds, not exact bills — a real session legitimately
needs a large context. They're deliberately conservative and always shown with the
evidence they're based on.

## Tech

Python (pydantic, pandas, typer, jinja2, anthropic) · FastAPI · React + Vite +
TailwindCSS + Recharts · pytest.

```bash
pytest          # run the test suite
```
