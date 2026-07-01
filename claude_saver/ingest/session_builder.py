"""Reconstruct `Session` objects from raw transcript events.

Tool results live in the *user* message that follows the assistant's `tool_use`, so we
collect result sizes by `tool_use_id` and attach them back onto the originating
`ToolEvent` once the whole file has been read.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ..models import Session, TokenUsage, ToolEvent, Turn
from .transcript_reader import TranscriptFile, read_events


def _parse_ts(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_usage(raw: dict | None) -> TokenUsage | None:
    if not isinstance(raw, dict):
        return None
    cache_creation = raw.get("cache_creation") or {}
    return TokenUsage(
        input_tokens=int(raw.get("input_tokens") or 0),
        output_tokens=int(raw.get("output_tokens") or 0),
        cache_creation_input_tokens=int(raw.get("cache_creation_input_tokens") or 0),
        cache_read_input_tokens=int(raw.get("cache_read_input_tokens") or 0),
        ephemeral_5m_input_tokens=int(cache_creation.get("ephemeral_5m_input_tokens") or 0),
        ephemeral_1h_input_tokens=int(cache_creation.get("ephemeral_1h_input_tokens") or 0),
    )


def _content_blocks(message: dict) -> list:
    content = message.get("content")
    if isinstance(content, list):
        return content
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return []


def _result_text_size(content) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        size = 0
        for block in content:
            if isinstance(block, dict):
                size += len(block.get("text") or "")
            elif isinstance(block, str):
                size += len(block)
        return size
    return 0


def build_session(tf: TranscriptFile) -> Session | None:
    """Build a single `Session` from one transcript file, or None if it has no turns."""
    is_subagent = "subagents" in tf.path.parts or tf.session_id.startswith("agent-")
    session = Session(session_id=tf.session_id, project=tf.project, is_subagent=is_subagent)
    result_sizes: dict[str, tuple[int, bool]] = {}  # tool_use_id -> (size, is_error)
    turn_index = 0

    for event in read_events(tf.path):
        etype = event.get("type")

        # Session-level metadata (take the first non-empty value we see).
        if not session.cwd and isinstance(event.get("cwd"), str):
            session.cwd = event["cwd"]
        if not session.git_branch and isinstance(event.get("gitBranch"), str):
            session.git_branch = event["gitBranch"]
        if not session.slug and isinstance(event.get("slug"), str):
            session.slug = event["slug"]

        # Human-readable session title (intent) emitted as its own event.
        if etype == "ai-title":
            title = event.get("title") or event.get("content")
            if isinstance(title, str) and not session.slug:
                session.slug = title
            continue

        if etype not in ("user", "assistant"):
            continue

        message = event.get("message")
        if not isinstance(message, dict):
            continue

        ts = _parse_ts(event.get("timestamp"))
        if ts is not None:
            if session.started_at is None:
                session.started_at = ts
            session.ended_at = ts

        blocks = _content_blocks(message)
        turn = Turn(
            index=turn_index,
            role=message.get("role", etype),
            timestamp=ts,
            model=message.get("model") if etype == "assistant" else None,
            usage=_parse_usage(message.get("usage")) if etype == "assistant" else None,
        )

        texts: list[str] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                texts.append(block.get("text") or "")
            elif btype == "tool_use":
                turn.tools.append(
                    ToolEvent(
                        tool_use_id=block.get("id") or "",
                        name=block.get("name") or "",
                        input=block.get("input") if isinstance(block.get("input"), dict) else {},
                        turn_index=turn_index,
                    )
                )
            elif btype == "tool_result":
                tid = block.get("tool_use_id") or ""
                if tid:
                    result_sizes[tid] = (
                        _result_text_size(block.get("content")),
                        bool(block.get("is_error")),
                    )

        turn.text = "\n".join(t for t in texts if t).strip()
        if turn.role == "user" and turn.text and not session.first_user_prompt:
            session.first_user_prompt = turn.text

        session.turns.append(turn)
        turn_index += 1

    # Attach tool-result sizes back onto the originating tool calls.
    for tool in session.all_tools:
        if tool.tool_use_id in result_sizes:
            size, is_error = result_sizes[tool.tool_use_id]
            tool.result_size = size
            tool.is_error = is_error

    return session if session.turns else None


def build_sessions(files: list[TranscriptFile]) -> list[Session]:
    sessions: list[Session] = []
    for tf in files:
        s = build_session(tf)
        if s is not None:
            sessions.append(s)
    return sessions


def load_session_from_path(path: str | Path) -> Session | None:
    p = Path(path)
    tf = TranscriptFile(path=p, project=p.parent.name, session_id=p.stem, mtime=0.0)
    return build_session(tf)
