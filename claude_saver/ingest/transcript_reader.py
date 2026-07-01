"""Locate and read Claude Code transcript files (`.jsonl`).

Claude Code stores one JSONL file per session under
`~/.claude/projects/<project-slug>/<session-uuid>.jsonl`, where each line is a JSON
event. This module finds those files and yields raw event dicts. It is intentionally
lenient: malformed lines are skipped rather than aborting the whole run.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


def default_projects_dir() -> Path:
    """The standard Claude Code transcript root for the current machine."""
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    base = Path(env) if env else Path.home() / ".claude"
    return base / "projects"


@dataclass
class TranscriptFile:
    path: Path
    project: str  # parent directory name (project slug)
    session_id: str  # file stem (session uuid)
    mtime: float


def find_transcripts(projects_dir: Path | None = None) -> list[TranscriptFile]:
    """Return all `.jsonl` transcript files under the projects directory."""
    root = projects_dir or default_projects_dir()
    if not root.exists():
        return []
    files: list[TranscriptFile] = []
    for path in root.rglob("*.jsonl"):
        if not path.is_file():
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        files.append(
            TranscriptFile(
                path=path,
                project=path.parent.name,
                session_id=path.stem,
                mtime=mtime,
            )
        )
    return sorted(files, key=lambda f: f.mtime)


def read_events(path: Path) -> Iterator[dict]:
    """Yield parsed JSON event dicts from a transcript file, skipping bad lines."""
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    yield obj
    except OSError:
        return
