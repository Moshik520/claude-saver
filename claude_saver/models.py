"""Domain models for a reconstructed Claude Code session.

The raw transcript is a JSONL stream of heterogeneous events. These models are the
clean, validated representation the rest of the pipeline works against. Parsing the
messy raw lines into these objects happens in `ingest.session_builder`.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TokenUsage(BaseModel):
    """Token accounting for a single assistant turn, straight from `message.usage`."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    # Breakdown of cache writes by TTL bucket (from usage.cache_creation).
    ephemeral_5m_input_tokens: int = 0
    ephemeral_1h_input_tokens: int = 0

    @property
    def total_input(self) -> int:
        """All input-side tokens, however billed."""
        return (
            self.input_tokens
            + self.cache_creation_input_tokens
            + self.cache_read_input_tokens
        )

    @property
    def total(self) -> int:
        return self.total_input + self.output_tokens

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_creation_input_tokens=self.cache_creation_input_tokens
            + other.cache_creation_input_tokens,
            cache_read_input_tokens=self.cache_read_input_tokens
            + other.cache_read_input_tokens,
            ephemeral_5m_input_tokens=self.ephemeral_5m_input_tokens
            + other.ephemeral_5m_input_tokens,
            ephemeral_1h_input_tokens=self.ephemeral_1h_input_tokens
            + other.ephemeral_1h_input_tokens,
        )


class ToolEvent(BaseModel):
    """A single tool invocation, with its result size attached (matched by id)."""

    tool_use_id: str = ""
    name: str = ""
    input: dict = Field(default_factory=dict)
    result_size: int = 0  # characters of the tool_result content
    is_error: bool = False
    turn_index: int = 0

    @property
    def file_path(self) -> str | None:
        fp = self.input.get("file_path")
        return fp if isinstance(fp, str) else None

    @property
    def command(self) -> str | None:
        cmd = self.input.get("command")
        return cmd if isinstance(cmd, str) else None

    @property
    def has_read_limit(self) -> bool:
        return self.input.get("limit") is not None


class Turn(BaseModel):
    """One message in the conversation (user or assistant)."""

    index: int
    role: str  # "user" | "assistant"
    timestamp: datetime | None = None
    model: str | None = None
    text: str = ""
    usage: TokenUsage | None = None
    tools: list[ToolEvent] = Field(default_factory=list)


class Session(BaseModel):
    """A fully reconstructed Claude Code session."""

    session_id: str
    slug: str = ""
    cwd: str = ""
    git_branch: str = ""
    project: str = ""  # the .claude/projects subdirectory name
    is_subagent: bool = False  # subagent transcripts live under a subagents/ dir
    started_at: datetime | None = None
    ended_at: datetime | None = None
    first_user_prompt: str = ""
    turns: list[Turn] = Field(default_factory=list)

    # ---- aggregate helpers -------------------------------------------------
    @property
    def usage(self) -> TokenUsage:
        total = TokenUsage()
        for t in self.turns:
            if t.usage is not None:
                total = total + t.usage
        return total

    @property
    def models_used(self) -> list[str]:
        seen: list[str] = []
        for t in self.turns:
            if t.model and t.model not in seen:
                seen.append(t.model)
        return seen

    @property
    def assistant_turns(self) -> list[Turn]:
        return [t for t in self.turns if t.role == "assistant"]

    @property
    def all_tools(self) -> list[ToolEvent]:
        return [tool for t in self.turns for tool in t.tools]

    def files_touched(self) -> set[str]:
        """Files read or edited in this session (by tool calls that carry a path)."""
        out: set[str] = set()
        for tool in self.all_tools:
            if tool.file_path:
                out.add(tool.file_path)
        return out
