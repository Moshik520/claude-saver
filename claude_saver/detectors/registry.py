"""Registry that runs every micro detector over a session."""

from __future__ import annotations

from ..models import Session
from .base import Detector, Finding
from .bloated_reads import BloatedReadsDetector
from .cache_busting import CacheBustingDetector
from .claude_md_bloat import ClaudeMdBloatDetector
from .duplicate_reads import DuplicateReadsDetector
from .high_churn import HighChurnDetector
from .stale_context import StaleContextDetector
from .unused_cache import UnusedCacheDetector

ALL_DETECTORS: list[Detector] = [
    DuplicateReadsDetector(),
    BloatedReadsDetector(),
    CacheBustingDetector(),
    UnusedCacheDetector(),
    StaleContextDetector(),
    ClaudeMdBloatDetector(),
    HighChurnDetector(),
]


def run_detectors(session: Session, detectors: list[Detector] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    for det in detectors or ALL_DETECTORS:
        try:
            findings.extend(det.detect(session))
        except Exception:
            # A misbehaving detector should never abort the whole report.
            continue
    return findings
