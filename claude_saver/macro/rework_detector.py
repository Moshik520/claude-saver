"""Detect abandoned-and-rebuilt work across the sessions of a work thread.

Concrete signal: the same file is created with `Write` (a from-scratch overwrite, not an
incremental `Edit`) in two or more *different* sessions of the same thread. That is the
fingerprint of "built it, threw it away, started over" — the strategic waste the report
exists to surface. We estimate the wasted spend as the cost of the earlier session(s)
whose output was later rewritten.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .cluster import WorkThread
from .digest import SessionDigest


@dataclass
class ReworkFinding:
    thread_id: int
    thread_label: str
    rewritten_files: list[str]
    abandoned_session_ids: list[str]
    wasted_tokens: int
    wasted_usd: float
    timeline: list[str] = field(default_factory=list)
    is_estimate: bool = True

    @property
    def severity(self) -> str:
        return "high" if self.wasted_usd >= 0.5 else "medium"


def _short(path: str) -> str:
    return path.replace("\\", "/").split("/")[-1]


def detect_rework(thread: WorkThread) -> ReworkFinding | None:
    """Return a rework finding for the thread, or None if no rebuild pattern is found."""
    if len(thread.digests) < 2:
        return None

    sessions = sorted(
        thread.digests, key=lambda d: (d.started_at is None, d.started_at)
    )

    # For each file: the ordered list of session indices that created it with Write.
    write_sessions: dict[str, list[int]] = {}
    for idx, d in enumerate(sessions):
        for f in d.files_written:
            write_sessions.setdefault(f, []).append(idx)

    rewritten = {f: idxs for f, idxs in write_sessions.items() if len(set(idxs)) >= 2}
    if not rewritten:
        return None

    # Sessions that did an early build later overwritten = every write-session index
    # except the last one, across all rewritten files.
    abandoned_idx: set[int] = set()
    for idxs in rewritten.values():
        uniq = sorted(set(idxs))
        abandoned_idx.update(uniq[:-1])

    abandoned = [sessions[i] for i in sorted(abandoned_idx)]
    wasted_tokens = sum(d.total_tokens for d in abandoned)
    wasted_usd = sum(d.cost_usd for d in abandoned)

    timeline: list[str] = []
    for i, d in enumerate(sessions):
        when = d.started_at.date().isoformat() if d.started_at else "?"
        marker = "  ↳ rebuilt here" if i in abandoned_idx else ""
        timeline.append(f"{when}  {d.intent[:70]}{marker}")

    return ReworkFinding(
        thread_id=thread.id,
        thread_label=thread.label(),
        rewritten_files=[_short(f) for f in sorted(rewritten)],
        abandoned_session_ids=[d.session_id for d in abandoned],
        wasted_tokens=wasted_tokens,
        wasted_usd=wasted_usd,
        timeline=timeline,
    )
