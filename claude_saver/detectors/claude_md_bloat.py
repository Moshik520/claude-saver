"""Detect a bloated CLAUDE.md that rides in the cached prefix of every request.

CLAUDE.md sits in the cached prefix of every turn. A large one is paid for (at the
cache-read rate) on every single request of every session in that project. We measure
the file statically and charge the excess over a lean budget across the session's turns.
"""

from __future__ import annotations

from pathlib import Path

from ..models import Session
from ..pricing import rates_for
from .base import Finding, approx_tokens

_BUDGET_TOKENS = 2_000  # a lean CLAUDE.md


def _claude_md_chars(cwd: str) -> tuple[int, Path] | None:
    if not cwd:
        return None
    path = Path(cwd) / "CLAUDE.md"
    try:
        if path.is_file():
            return len(path.read_text(encoding="utf-8", errors="ignore")), path
    except OSError:
        return None
    return None


class ClaudeMdBloatDetector:
    name = "claude_md_bloat"
    category = "claude_md_bloat"

    def detect(self, session: Session) -> list[Finding]:
        found = _claude_md_chars(session.cwd)
        if not found:
            return []
        chars, path = found
        md_tokens = approx_tokens(chars)
        if md_tokens <= _BUDGET_TOKENS:
            return []

        turns = max(1, len(session.assistant_turns))
        excess = md_tokens - _BUDGET_TOKENS
        wasted_tokens = excess * turns  # carried in every turn
        r = rates_for(session.turns[-1].model if session.turns else None)
        wasted_usd = wasted_tokens * r.cache_read / 1_000_000
        return [
            Finding(
                detector=self.name,
                category=self.category,
                session_id=session.session_id,
                title=f"CLAUDE.md is ~{md_tokens:,} tokens (lean target ≈ {_BUDGET_TOKENS:,})",
                wasted_tokens=wasted_tokens,
                wasted_usd=wasted_usd,
                recommendation=(
                    f"Trim {path} toward ~{_BUDGET_TOKENS:,} tokens — move rarely-needed detail "
                    "into linked docs the agent loads on demand."
                ),
                evidence=[
                    f"{path}: ~{md_tokens:,} tokens × {turns} turns this session"
                ],
                severity="medium" if md_tokens < 6000 else "high",
            )
        ]
