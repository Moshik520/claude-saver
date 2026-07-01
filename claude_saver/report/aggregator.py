"""Assemble the per-user monthly report from sessions, findings, and macro analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ..detectors import Finding, run_detectors
from ..macro import build_digest, cluster_sessions, detect_rework
from ..macro.prompt_review import human_prompts, pick_examples, prompt_quality
from ..macro.rework_detector import ReworkFinding
from ..macro.strategist import CATEGORY_LABELS, strategic_narrative
from ..models import Session
from ..pricing import cost_usd


@dataclass
class CategorySummary:
    category: str
    label: str
    count: int
    wasted_tokens: int
    wasted_usd: float


@dataclass
class SessionCostRow:
    session_id: str
    label: str
    project: str
    started: str
    turns: int
    tokens: int
    cost_usd: float
    prompts: int = 0
    vague_prompts: int = 0


@dataclass
class Report:
    user: str
    period: str  # "2026-06" or "all time"
    generated_at: str
    session_count: int
    total_tokens: int
    total_cost_usd: float

    micro_categories: list[CategorySummary] = field(default_factory=list)
    micro_findings: list[Finding] = field(default_factory=list)
    concrete_waste_usd: float = 0.0
    estimated_waste_usd: float = 0.0

    reworks: list[ReworkFinding] = field(default_factory=list)
    rework_waste_usd: float = 0.0

    top_sessions: list[SessionCostRow] = field(default_factory=list)
    narrative: str = ""
    narrative_used_llm: bool = False

    total_prompts: int = 0
    vague_prompts: int = 0
    lang: str = "he"

    @property
    def total_potential_savings_usd(self) -> float:
        return self.concrete_waste_usd + self.estimated_waste_usd + self.rework_waste_usd

    @property
    def savings_pct(self) -> float:
        if self.total_cost_usd <= 0:
            return 0.0
        return 100.0 * self.total_potential_savings_usd / self.total_cost_usd

    @property
    def prompt_clarity_pct(self) -> float:
        """Share of the developer's prompts that were specific (not vague)."""
        if self.total_prompts <= 0:
            return 100.0
        return 100.0 * (self.total_prompts - self.vague_prompts) / self.total_prompts


# Categories whose dollar figures are rough estimates rather than concrete waste.
_ESTIMATE_CATEGORIES = {"stale_context", "claude_md_bloat", "unused_cache", "high_churn"}


def _parse_day(value: str | date | None) -> date | None:
    """Accept an ISO 'YYYY-MM-DD' string or a date; return a date or None."""
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _in_scope(
    session: Session, month: str | None, start: date | None, end: date | None
) -> bool:
    """Keep a session if it falls within the requested month or [start, end] range.

    A date range (start/end) takes precedence over month when given. Either bound of
    the range is optional, so an open-ended range (only start, or only end) works.
    """
    ts = session.started_at
    if start is not None or end is not None:
        if ts is None:
            return False
        day = ts.date()
        if start is not None and day < start:
            return False
        if end is not None and day > end:
            return False
        return True
    if not month:
        return True
    return ts is not None and ts.strftime("%Y-%m") == month


def _period_label(month: str | None, start: date | None, end: date | None) -> str:
    if start is not None or end is not None:
        lo = start.isoformat() if start else "…"
        hi = end.isoformat() if end else "…"
        return f"{lo} → {hi}"
    return month or "all time"


def build_report(
    sessions: list[Session],
    *,
    user: str,
    month: str | None = None,
    start: str | date | None = None,
    end: str | date | None = None,
    generated_at: datetime,
    enable_llm: bool = True,
    lang: str = "he",
) -> Report:
    lang = lang if lang in ("he", "en") else "he"
    labels = CATEGORY_LABELS[lang]
    start_d = _parse_day(start)
    end_d = _parse_day(end)
    scoped = [s for s in sessions if _in_scope(s, month, start_d, end_d)]

    total_tokens = 0
    total_cost = 0.0
    total_prompts = 0
    vague_prompts = 0
    all_findings: list[Finding] = []
    cost_rows: list[SessionCostRow] = []

    for s in scoped:
        digest = build_digest(s)
        total_tokens += digest.total_tokens
        total_cost += digest.cost_usd
        all_findings.extend(run_detectors(s))
        if not s.is_subagent:
            n_prompts, n_vague = prompt_quality(s)
            total_prompts += n_prompts
            vague_prompts += n_vague
            cost_rows.append(
                SessionCostRow(
                    session_id=s.session_id,
                    label=(s.slug or digest.intent[:50] or s.session_id[:8]).replace("-", " "),
                    project=s.project,
                    started=s.started_at.date().isoformat() if s.started_at else "?",
                    turns=len(s.turns),
                    tokens=digest.total_tokens,
                    cost_usd=digest.cost_usd,
                    prompts=n_prompts,
                    vague_prompts=n_vague,
                )
            )

    # Micro: group findings by category.
    cats: dict[str, CategorySummary] = {}
    concrete = 0.0
    estimated = 0.0
    for f in all_findings:
        c = cats.get(f.category)
        if c is None:
            c = CategorySummary(
                category=f.category,
                label=labels.get(f.category, f.category),
                count=0,
                wasted_tokens=0,
                wasted_usd=0.0,
            )
            cats[f.category] = c
        c.count += 1
        c.wasted_tokens += f.wasted_tokens
        c.wasted_usd += f.wasted_usd
        if f.category in _ESTIMATE_CATEGORIES:
            estimated += f.wasted_usd
        else:
            concrete += f.wasted_usd

    micro_categories = sorted(cats.values(), key=lambda c: c.wasted_usd, reverse=True)

    # Macro: cluster + rework across the scoped sessions.
    digests = [build_digest(s) for s in scoped]
    threads = cluster_sessions(digests)
    reworks = [r for t in threads if (r := detect_rework(t))]
    rework_waste = sum(r.wasted_usd for r in reworks)

    # Friendly label per session, so the narrative can name a session in plain words
    # instead of a raw UUID.
    session_labels = {
        s.session_id: (s.slug or s.first_user_prompt[:40] or s.project).strip()
        for s in scoped
    }

    # Real prompts the developer typed in the most expensive sessions, for phrasing
    # coaching. Sample only the top few sessions to keep it small and on-point.
    sessions_by_id = {s.session_id: s for s in scoped}
    prompt_samples: list[dict] = []
    for row in sorted(cost_rows, key=lambda r: r.cost_usd, reverse=True)[:3]:
        s = sessions_by_id.get(row.session_id)
        if s is None:
            continue
        examples = pick_examples(human_prompts(s))
        if examples:
            prompt_samples.append(
                {"label": row.label, "cost": row.cost_usd, "prompts": examples}
            )

    narrative, used_llm = strategic_narrative(
        threads, reworks, all_findings, session_labels, prompt_samples,
        lang=lang, enable_llm=enable_llm,
    )

    cost_rows.sort(key=lambda r: r.cost_usd, reverse=True)

    return Report(
        user=user,
        period=_period_label(month, start_d, end_d),
        generated_at=generated_at.strftime("%Y-%m-%d %H:%M"),
        session_count=len([s for s in scoped if not s.is_subagent]),
        total_tokens=total_tokens,
        total_cost_usd=total_cost,
        micro_categories=micro_categories,
        micro_findings=sorted(all_findings, key=lambda f: f.wasted_usd, reverse=True),
        concrete_waste_usd=concrete,
        estimated_waste_usd=estimated,
        reworks=reworks,
        rework_waste_usd=rework_waste,
        top_sessions=cost_rows[:15],
        narrative=narrative,
        narrative_used_llm=used_llm,
        total_prompts=total_prompts,
        vague_prompts=vague_prompts,
        lang=lang,
    )
