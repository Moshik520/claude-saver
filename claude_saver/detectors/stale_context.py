"""Detect long sessions dragging a large context that was never compacted.

Every turn re-sends the whole conversation. In a long session that never ran
`/compact` or `/clear`, the cached context keeps growing — and each turn pays the
cache-read cost of carrying it, including parts no longer relevant. We estimate the
cost of carrying context above a reasonable budget across the session's turns.
"""

from __future__ import annotations

from ..models import Session
from ..pricing import rates_for
from .base import Finding

# Context size (cache_read tokens per turn) above which we consider the tail "draggable".
# Deliberately conservative: a real agentic task legitimately needs a large context, so
# we only count the part carried well beyond a generous working budget, and flag it as
# an estimate. The goal is to surface "you never compacted", not to bill every token.
_CONTEXT_BUDGET = 120_000
_MIN_TURNS = 25


class StaleContextDetector:
    name = "stale_context"
    category = "stale_context"

    def detect(self, session: Session) -> list[Finding]:
        assistant = [t for t in session.assistant_turns if t.usage]
        if len(assistant) < _MIN_TURNS:
            return []

        over_budget_tokens = 0
        turns_over = 0
        for turn in assistant:
            excess = turn.usage.cache_read_input_tokens - _CONTEXT_BUDGET
            if excess > 0:
                over_budget_tokens += excess
                turns_over += 1

        if turns_over < 8 or over_budget_tokens <= 0:
            return []

        r = rates_for(assistant[-1].model)
        wasted_usd = over_budget_tokens * r.cache_read / 1_000_000
        return [
            Finding(
                detector=self.name,
                category=self.category,
                session_id=session.session_id,
                title=f"Long session ({len(assistant)} turns) carried oversized context",
                wasted_tokens=over_budget_tokens,
                wasted_usd=wasted_usd,
                recommendation=(
                    "Run /compact at natural task boundaries, or /clear when switching tasks, "
                    "so stale history stops riding along in every turn."
                ),
                evidence=[
                    f"{turns_over} turns carried >{_CONTEXT_BUDGET:,} cached context tokens"
                ],
                severity="medium",
                meta={"turns": len(assistant), "turns_over": turns_over},
            )
        ]
