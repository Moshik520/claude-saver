"""Detect cache writes that expired during a gap and had to be re-created.

The default cache TTL is 5 minutes. When a developer pauses longer than that
(meeting, lunch) and then continues, the cache has expired and the next turn pays to
re-write it. A 1-hour TTL (or `ENABLE_PROMPT_CACHING_1H=1`) would have avoided the
repeated write.
"""

from __future__ import annotations

from datetime import timedelta

from ..models import Session
from ..pricing import rates_for
from .base import Finding

_TTL_5M = timedelta(minutes=5)
_MAX_GAP = timedelta(hours=1)  # beyond this a 1h TTL wouldn't have helped either


class UnusedCacheDetector:
    name = "unused_cache"
    category = "unused_cache"

    def detect(self, session: Session) -> list[Finding]:
        assistant = [t for t in session.assistant_turns if t.timestamp and t.usage]
        if len(assistant) < 2:
            return []

        rewrite_tokens = 0
        gaps = 0
        prev_ts = assistant[0].timestamp
        for turn in assistant[1:]:
            gap = turn.timestamp - prev_ts
            prev_ts = turn.timestamp
            if _TTL_5M < gap <= _MAX_GAP:
                creation = turn.usage.cache_creation_input_tokens
                if creation > 1000:
                    rewrite_tokens += creation
                    gaps += 1

        if rewrite_tokens <= 0:
            return []

        r = rates_for(assistant[-1].model)
        extra_per_token = r.cache_write_5m - r.cache_read
        wasted_usd = rewrite_tokens * extra_per_token / 1_000_000
        return [
            Finding(
                detector=self.name,
                category=self.category,
                session_id=session.session_id,
                title=f"Cache expired during {gaps} pause(s), re-writing {rewrite_tokens:,} tokens",
                wasted_tokens=rewrite_tokens,
                wasted_usd=wasted_usd,
                recommendation=(
                    "For sessions with pauses, enable the 1-hour cache TTL "
                    "(ENABLE_PROMPT_CACHING_1H=1) so the cache survives short breaks."
                ),
                evidence=[
                    f"{gaps} gap(s) of 5-60 min, each followed by a cache re-write"
                ],
                severity="low",
                meta={"pauses": gaps},
            )
        ]
