"""Surface the developer's *own* prompts, for prompt-quality coaching.

The rest of the analysis looks at agent behavior; this looks at what the developer
actually typed, so the coach can quote real messages and suggest better phrasing. Only
a small sample from the most expensive sessions is used, and anything that looks like a
secret is redacted before it can be sent to the LLM.
"""

from __future__ import annotations

import re

from ..models import Session

# User "turns" that aren't real human prompts (auto-continuations, slash-command
# expansions, injected reminders, interrupt markers, pasted tool noise).
_BOILERPLATE = (
    "This session is being continued",
    "<command-name>",
    "<command-message>",
    "<local-command",
    "<system-reminder>",
    "Caveat:",
    "[Request interrupted",
)

# Redact anything key-shaped before it leaves the machine.
_SECRET = re.compile(
    r"(sk-ant-[\w-]{6,}|ghp_[\w]{6,}|AKIA[0-9A-Z]{8,}"
    r"|(?i:api[_-]?key\s*[=:]\s*)\S+)"
)

_MAX_CHARS = 220  # keep each quoted prompt short


def _redact(text: str) -> str:
    return _SECRET.sub("<redacted>", text)


def human_prompts(session: Session) -> list[str]:
    """Real developer-written prompts from a session, boilerplate filtered, secrets redacted."""
    out: list[str] = []
    for turn in session.turns:
        if turn.role != "user":
            continue
        txt = (turn.text or "").strip()
        if not txt:
            continue
        head = txt[:40]
        if any(txt.startswith(b) or b in head for b in _BOILERPLATE):
            continue
        out.append(_redact(txt))
    return out


# Concrete "anchors" that make a short prompt specific enough to act on: code, file
# names, error terms, or Hebrew words for the thing being pointed at.
_ANCHOR = re.compile(
    r"[`/]|\.(?:js|ts|tsx|jsx|py|css|html|json|md)\b|\(\)|\d{2,}"
    r"|error|null|undefined|function|typeerror|http|api"
    r"|כפתור|קובץ|שורה|פונקציה|כתובת|שגיאה|מסך|דף|טבלה|שדה|כפתורים",
    re.IGNORECASE,
)


def is_vague(prompt: str) -> bool:
    """A prompt is 'vague' if it's short and carries no concrete anchor — the kind that
    forces the agent to guess or investigate ('לא עובד', 'עדיין ריק', 'כן תבנה')."""
    words = prompt.split()
    if len(words) >= 8:
        return False
    if _ANCHOR.search(prompt):
        return False
    return len(words) <= 5


def prompt_quality(session: Session) -> tuple[int, int]:
    """(total human prompts, how many of them were vague) for a session."""
    prompts = human_prompts(session)
    vague = sum(1 for p in prompts if is_vague(p))
    return len(prompts), vague


def pick_examples(prompts: list[str], k: int = 4) -> list[str]:
    """A small, coachable sample: the opening prompt (sets scope) plus the shortest
    few (terse/vague prompts are the most improvable). Deduplicated and length-capped."""
    if not prompts:
        return []
    chosen: list[str] = [prompts[0]]  # opening prompt
    rest = sorted(prompts[1:], key=len)  # shortest (vaguest) first
    for p in rest:
        if len(chosen) >= k:
            break
        if p not in chosen and len(p) > 3:  # skip near-empty acks like "כן"
            chosen.append(p)
    return [p[:_MAX_CHARS] for p in chosen]
