"""Shared types for the micro (layer-1) waste detectors.

Each detector is a deterministic function from a `Session` to a list of `Finding`s.
A finding quantifies wasted tokens and dollars with concrete evidence, so the report
can show *why* the waste was flagged — never an unexplained number.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..models import Session

# Rough chars→tokens ratio. The transcripts don't store per-tool-result token counts,
# so tool-content waste is always an estimate; ~4 chars/token is the usual heuristic.
_CHARS_PER_TOKEN = 4.0


def approx_tokens(chars: int) -> int:
    return int(max(0, chars) / _CHARS_PER_TOKEN)


@dataclass
class Finding:
    detector: str
    category: str
    session_id: str
    title: str
    wasted_tokens: int
    wasted_usd: float
    recommendation: str
    evidence: list[str] = field(default_factory=list)
    is_estimate: bool = True
    severity: str = "medium"  # low | medium | high
    # Structured, language-neutral facts about the finding (file name, counts, …) so a
    # narrative can render a clean example in any language instead of splicing English.
    meta: dict = field(default_factory=dict)


class Detector(Protocol):
    name: str
    category: str

    def detect(self, session: Session) -> list[Finding]: ...
