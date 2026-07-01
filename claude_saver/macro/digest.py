"""Compact, deterministic per-session digest.

The macro layer never feeds raw transcripts to an LLM — it works off these small
digests (intent + files touched + token totals). This keeps cross-session analysis
cheap and bounded regardless of how large the underlying sessions are.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from ..models import Session
from ..pricing import cost_usd

_RM = re.compile(r"\b(rm|del|rmdir|Remove-Item|Remove-Item -Recurse)\b", re.IGNORECASE)
_INTENT_MAX = 280


@dataclass
class SessionDigest:
    session_id: str
    project: str
    cwd: str
    slug: str
    intent: str  # short human-readable statement of what the session was about
    started_at: datetime | None
    ended_at: datetime | None
    turns: int
    total_tokens: int
    cost_usd: float
    is_subagent: bool
    files_written: set[str] = field(default_factory=set)
    files_edited: set[str] = field(default_factory=set)
    files_read: set[str] = field(default_factory=set)
    files_deleted_hint: bool = False  # a delete-shaped Bash command was seen

    @property
    def files_touched(self) -> set[str]:
        return self.files_written | self.files_edited | self.files_read


def _intent(session: Session) -> str:
    parts = []
    if session.slug:
        parts.append(session.slug.replace("-", " "))
    if session.first_user_prompt:
        parts.append(session.first_user_prompt)
    text = " — ".join(parts).strip() or "(no recorded intent)"
    text = " ".join(text.split())  # collapse whitespace/newlines
    return text[:_INTENT_MAX]


def build_digest(session: Session) -> SessionDigest:
    written: set[str] = set()
    edited: set[str] = set()
    read: set[str] = set()
    delete_hint = False

    for tool in session.all_tools:
        if tool.name == "Write" and tool.file_path:
            written.add(tool.file_path)
        elif tool.name in ("Edit", "MultiEdit", "NotebookEdit") and tool.file_path:
            edited.add(tool.file_path)
        elif tool.name == "Read" and tool.file_path:
            read.add(tool.file_path)
        elif tool.name in ("Bash", "PowerShell") and tool.command and _RM.search(tool.command):
            delete_hint = True

    total_cost = 0.0
    total_tokens = 0
    for t in session.turns:
        if t.usage is not None:
            total_cost += cost_usd(t.usage, t.model)
            total_tokens += t.usage.total

    return SessionDigest(
        session_id=session.session_id,
        project=session.project,
        cwd=session.cwd,
        slug=session.slug,
        intent=_intent(session),
        started_at=session.started_at,
        ended_at=session.ended_at,
        turns=len(session.turns),
        total_tokens=total_tokens,
        cost_usd=total_cost,
        is_subagent=session.is_subagent,
        files_written=written,
        files_edited=edited,
        files_read=read,
        files_deleted_hint=delete_hint,
    )
