"""Detect a single file being rewritten over and over in one session ("churn").

This is a *behavioral* signal, not a token micro-leak. When one file is edited dozens
or hundreds of times in a session, the work wasn't converging — usually a sign that the
requirements weren't clear up front, or that the agent was stuck in a trial-and-error
loop. The fix is on the developer's side: scope the task / write a short spec before
starting, or step in to redirect when you notice the thrashing.

We estimate the avoidable cost as the *output* tokens (the expensive side) the model
generated rewriting the file beyond a reasonable number of passes. It's an upper-bound
estimate — a genuinely large feature can need many edits — so it's flagged as such.
"""

from __future__ import annotations

from collections import defaultdict

from ..models import Session, ToolEvent
from ..pricing import rates_for
from .base import Finding, approx_tokens

_EDITORS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
_MIN_EDITS = 25          # below this, edit count is normal — don't flag
_CONVERGED_BUDGET = 12   # a focused change usually settles within ~this many passes


def _written_chars(tool: ToolEvent) -> int:
    """Characters the model generated in this edit/write — its output for that call."""
    inp = tool.input
    if tool.name == "MultiEdit":
        edits = inp.get("edits")
        if isinstance(edits, list):
            return sum(len(e.get("new_string") or "") for e in edits if isinstance(e, dict))
        return 0
    if tool.name in ("Write", "NotebookEdit"):
        return len(inp.get("content") or inp.get("file_text") or inp.get("new_source") or "")
    # Edit
    return len(inp.get("new_string") or "")


class HighChurnDetector:
    name = "high_churn"
    category = "high_churn"

    def detect(self, session: Session) -> list[Finding]:
        # Per file: ordered list of (chars written) for each edit, chronologically.
        writes: dict[str, list[int]] = defaultdict(list)
        for tool in session.all_tools:
            if tool.name in _EDITORS and tool.file_path:
                writes[tool.file_path].append(_written_chars(tool))

        r = rates_for(session.turns[-1].model if session.turns else None)
        out_rate = r.output / 1_000_000
        findings: list[Finding] = []
        for path, sizes in writes.items():
            n = len(sizes)
            if n < _MIN_EDITS:
                continue
            # Excess passes beyond a converged budget — the churn we can attribute.
            excess_chars = sum(sizes[_CONVERGED_BUDGET:])
            wasted_tokens = approx_tokens(excess_chars)
            if wasted_tokens <= 0:
                continue
            file_name = path.split(chr(92))[-1].split("/")[-1]
            findings.append(
                Finding(
                    detector=self.name,
                    category=self.category,
                    session_id=session.session_id,
                    title=f"{file_name} rewritten {n}× in one session (trial-and-error)",
                    wasted_tokens=wasted_tokens,
                    wasted_usd=wasted_tokens * out_rate,
                    recommendation=(
                        "Editing one file dozens of times in a session usually means the "
                        "requirements weren't settled up front. A short /plan pass or a clear "
                        "spec before coding — and stepping in to redirect when you see the "
                        "same file churn — cuts the back-and-forth dramatically."
                    ),
                    evidence=[
                        f"{path} was edited {n} times in this session "
                        f"(a focused change usually settles within ~{_CONVERGED_BUDGET})"
                    ],
                    is_estimate=True,
                    severity="high" if n >= 100 else "medium",
                    meta={"file": file_name, "edits": n},
                )
            )
        return findings
