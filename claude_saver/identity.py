"""User identity for attributing a report.

MVP: a single user = the local machine's transcripts. A company deployment would
aggregate uploaded transcripts and attribute by git author / OS user instead.
"""

from __future__ import annotations

import getpass


def current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "unknown"
