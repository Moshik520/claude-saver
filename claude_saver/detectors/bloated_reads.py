"""Detect oversized content dumped into context in a single tool call.

Two shapes: a Read of a large file with no `limit` (the whole file when a slice would
do), and a Bash `cat`/`grep -r`/`type` that returns thousands of lines straight into
the context window.
"""

from __future__ import annotations

import re

from ..models import Session, ToolEvent
from ..pricing import input_cost_per_token
from .base import Finding, approx_tokens

# Content above this size is "large enough that the whole thing probably wasn't needed".
_LARGE_RESULT_CHARS = 40_000  # ~10k tokens
# We don't claim the entire dump was waste — only the excess over a sane budget.
_BUDGET_CHARS = 8_000  # ~2k tokens
_DUMP_CMD = re.compile(r"\b(cat|type|grep\s+-r|grep\s+-R|rg\s+--no-filename|findstr)\b")


def _is_unbounded_big_read(tool: ToolEvent) -> bool:
    return (
        tool.name == "Read"
        and not tool.has_read_limit
        and tool.result_size > _LARGE_RESULT_CHARS
    )


def _is_context_dump(tool: ToolEvent) -> bool:
    if tool.name not in ("Bash", "PowerShell"):
        return False
    cmd = tool.command or ""
    return tool.result_size > _LARGE_RESULT_CHARS and bool(_DUMP_CMD.search(cmd))


class BloatedReadsDetector:
    name = "bloated_reads"
    category = "bloated_reads"

    def detect(self, session: Session) -> list[Finding]:
        rate = input_cost_per_token(session.turns[-1].model if session.turns else None)
        findings: list[Finding] = []
        for tool in session.all_tools:
            big_read = _is_unbounded_big_read(tool)
            dump = _is_context_dump(tool)
            if not (big_read or dump):
                continue
            wasted_tokens = approx_tokens(tool.result_size - _BUDGET_CHARS)
            if wasted_tokens <= 0:
                continue
            if big_read:
                what = (tool.file_path or "file").replace("\\", "/").split("/")[-1]
                title = f"Whole file '{what}' read without a limit"
                rec = "Use Read with offset/limit, or Grep, to pull only the relevant lines."
                meta = {"file": what}
            else:
                title = "Large command output dumped into context"
                rec = "Pipe through head/Select-Object or grep to a targeted match instead of dumping everything."
                meta = {"dump": True}
            findings.append(
                Finding(
                    detector=self.name,
                    category=self.category,
                    session_id=session.session_id,
                    title=title,
                    wasted_tokens=wasted_tokens,
                    wasted_usd=wasted_tokens * rate,
                    recommendation=rec,
                    evidence=[
                        f"{tool.name} call returned ~{approx_tokens(tool.result_size):,} tokens "
                        f"({tool.result_size:,} chars)"
                    ],
                    severity="high" if wasted_tokens > 8000 else "medium",
                    meta=meta,
                )
            )
        return findings
