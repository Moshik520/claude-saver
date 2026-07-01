"""Detect the same file being Read again without having changed since the last read.

Every Read re-injects the full file content as a tool_result, which then rides along
in the context on subsequent turns. Reading the same file twice pays for that content
twice — but only when the content is actually identical. If the file was `Edit`/`Write`-n
between two reads, the second read sees genuinely new content and is justified, so we do
*not* count it. This keeps actively-edited files (read-edit-read loops) from being flagged
as waste, and only bills re-reads of unchanged content that was already in context.
"""

from __future__ import annotations

from collections import defaultdict

from ..models import Session
from ..pricing import input_cost_per_token
from .base import Finding, approx_tokens

# Tool calls that change a file's content, making a subsequent re-read justified.
_MUTATORS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


class DuplicateReadsDetector:
    name = "duplicate_reads"
    category = "redundant_reads"

    def detect(self, session: Session) -> list[Finding]:
        # Per file: did we already read it, and has it changed since that read?
        seen_read: dict[str, bool] = defaultdict(bool)
        changed_since_read: dict[str, bool] = defaultdict(bool)
        redundant_chars: dict[str, int] = defaultdict(int)
        redundant_count: dict[str, int] = defaultdict(int)
        total_reads: dict[str, int] = defaultdict(int)

        # session.all_tools is in chronological order (turns in order, tools within turn).
        for tool in session.all_tools:
            path = tool.file_path
            if not path:
                continue
            if tool.name == "Read":
                total_reads[path] += 1
                # A re-read is waste only if the file hasn't changed since we last read it
                # — then its content is identical to what's already in the context.
                if seen_read[path] and not changed_since_read[path]:
                    redundant_chars[path] += tool.result_size
                    redundant_count[path] += 1
                seen_read[path] = True
                changed_since_read[path] = False
            elif tool.name in _MUTATORS:
                changed_since_read[path] = True

        rate = input_cost_per_token(session.turns[-1].model if session.turns else None)
        findings: list[Finding] = []
        for path, chars in redundant_chars.items():
            wasted_tokens = approx_tokens(chars)
            if wasted_tokens <= 0:
                continue
            file_name = path.split(chr(92))[-1].split("/")[-1]
            n = redundant_count[path]
            findings.append(
                Finding(
                    detector=self.name,
                    category=self.category,
                    session_id=session.session_id,
                    title=f"{file_name} re-read {n}× with no change in between",
                    wasted_tokens=wasted_tokens,
                    wasted_usd=wasted_tokens * rate,
                    recommendation=(
                        "When a file hasn't changed since you last read it, rely on the copy "
                        "already in context instead of reading it again. After your own Edit, "
                        "the updated region is already returned — no re-read needed."
                    ),
                    evidence=[
                        f"{path} re-read {n} time(s) with no Edit/Write in between "
                        f"(~{wasted_tokens:,} redundant tokens; {total_reads[path]} reads total)"
                    ],
                    severity="high" if wasted_tokens > 5000 else "medium",
                    meta={
                        "file": file_name,
                        "count": n,
                        "total_reads": total_reads[path],
                    },
                )
            )
        return findings