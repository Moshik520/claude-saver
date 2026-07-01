"""Group session digests into "work threads" — sessions about the same feature.

Primary signal: overlap of *written/edited* files (reads are too noisy — every session
reads common files). Secondary signal: lexical similarity of the stated intent, used to
merge threads that worked toward the same goal in different files. An optional
embedding-based merge is available when sentence-transformers is installed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from .digest import SessionDigest

_WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9]{2,}")
_STOP = {
    "the", "and", "for", "with", "this", "that", "you", "your", "add", "fix",
    "make", "use", "new", "from", "into", "run", "get", "set", "see", "let",
    "want", "need", "should", "would", "claude", "code", "file", "files",
}
_INTENT_MERGE_THRESHOLD = 0.45


@dataclass
class WorkThread:
    id: int
    digests: list[SessionDigest] = field(default_factory=list)

    @property
    def session_ids(self) -> list[str]:
        return [d.session_id for d in self.digests]

    @property
    def intents(self) -> list[str]:
        return [d.intent for d in self.digests]

    @property
    def files(self) -> set[str]:
        out: set[str] = set()
        for d in self.digests:
            out |= d.files_written | d.files_edited
        return out

    @property
    def total_cost_usd(self) -> float:
        return sum(d.cost_usd for d in self.digests)

    @property
    def total_tokens(self) -> int:
        return sum(d.total_tokens for d in self.digests)

    @property
    def started_at(self) -> datetime | None:
        times = [d.started_at for d in self.digests if d.started_at]
        return min(times) if times else None

    @property
    def ended_at(self) -> datetime | None:
        times = [d.ended_at for d in self.digests if d.ended_at]
        return max(times) if times else None

    def label(self) -> str:
        # Use the longest slug as the thread label, else the first intent.
        slugs = [d.slug for d in self.digests if d.slug]
        if slugs:
            return max(slugs, key=len).replace("-", " ")
        return self.intents[0][:60] if self.intents else f"thread {self.id}"


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _intent_tokens(intent: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(intent) if w.lower() not in _STOP}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def cluster_sessions(digests: list[SessionDigest]) -> list[WorkThread]:
    """Cluster non-subagent digests into work threads."""
    items = [d for d in digests if not d.is_subagent]
    n = len(items)
    if n == 0:
        return []

    uf = _UnionFind(n)

    # 1) Union sessions that share a written/edited file.
    file_to_idx: dict[str, list[int]] = {}
    for i, d in enumerate(items):
        for f in d.files_written | d.files_edited:
            file_to_idx.setdefault(f, []).append(i)
    for idxs in file_to_idx.values():
        for j in idxs[1:]:
            uf.union(idxs[0], j)

    # 2) Merge by intent similarity (catches "rebuilt in different files").
    tokens = [_intent_tokens(d.intent) for d in items]
    for i in range(n):
        for j in range(i + 1, n):
            if uf.find(i) == uf.find(j):
                continue
            if _jaccard(tokens[i], tokens[j]) >= _INTENT_MERGE_THRESHOLD:
                uf.union(i, j)

    # Build threads from the union-find roots.
    groups: dict[int, list[SessionDigest]] = {}
    for i, d in enumerate(items):
        groups.setdefault(uf.find(i), []).append(d)

    threads: list[WorkThread] = []
    for tid, (root, members) in enumerate(groups.items()):
        members.sort(key=lambda d: (d.started_at is None, d.started_at))
        threads.append(WorkThread(id=tid, digests=members))
    threads.sort(key=lambda t: t.total_cost_usd, reverse=True)
    return threads
