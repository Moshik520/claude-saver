"""Detect mid-session model switches that throw away the prompt cache.

The prompt cache is per-model. Switching model (or effort) mid-session forces the
entire conversation prefix to be re-written from scratch — visible as a spike in
`cache_creation_input_tokens` on the first turn after the switch.
"""

from __future__ import annotations

from ..models import Session
from ..pricing import rates_for
from .base import Finding


class CacheBustingDetector:
    name = "cache_busting"
    category = "cache_busting"

    def detect(self, session: Session) -> list[Finding]:
        assistant = session.assistant_turns
        if len(assistant) < 2:
            return []

        findings: list[Finding] = []
        prev_model: str | None = None
        for turn in assistant:
            model = turn.model
            if prev_model and model and model != prev_model and turn.usage:
                rewritten = turn.usage.cache_creation_input_tokens
                if rewritten > 1000:
                    r = rates_for(model)
                    # Extra cost of re-writing vs. having read from cache.
                    extra_per_token = r.cache_write_5m - r.cache_read
                    wasted_usd = rewritten * extra_per_token / 1_000_000
                    findings.append(
                        Finding(
                            detector=self.name,
                            category=self.category,
                            session_id=session.session_id,
                            title=f"Model switch mid-session re-wrote {rewritten:,} cached tokens",
                            wasted_tokens=rewritten,
                            wasted_usd=wasted_usd,
                            recommendation=(
                                "Avoid switching model/effort mid-session. Pick the model up front, "
                                "or start a fresh session for the new model."
                            ),
                            evidence=[f"Model changed {prev_model} → {model}; cache re-created"],
                            severity="medium",
                        )
                    )
            if model:
                prev_model = model
        return findings
