from datetime import datetime

from claude_saver.macro import build_digest, cluster_sessions, detect_rework
from claude_saver.models import Session, TokenUsage, ToolEvent, Turn


def _session(sid, *, when, written=(), edited=(), read=(), tokens=10000, slug=""):
    tools = []
    for p in written:
        tools.append(ToolEvent(name="Write", input={"file_path": p}))
    for p in edited:
        tools.append(ToolEvent(name="Edit", input={"file_path": p}))
    for p in read:
        tools.append(ToolEvent(name="Read", input={"file_path": p}, result_size=100))
    return Session(
        session_id=sid,
        slug=slug,
        cwd="/proj",
        started_at=when,
        ended_at=when,
        turns=[
            Turn(index=0, role="user", text="build the auth feature", timestamp=when),
            Turn(index=1, role="assistant", model="claude-opus-4-7",
                 timestamp=when, tools=tools,
                 usage=TokenUsage(input_tokens=tokens)),
        ],
    )


def test_digest_classifies_file_ops():
    s = _session("a", when=datetime(2026, 6, 1),
                 written=["/proj/auth.ts"], edited=["/proj/app.ts"], read=["/proj/x.ts"])
    d = build_digest(s)
    assert d.files_written == {"/proj/auth.ts"}
    assert d.files_edited == {"/proj/app.ts"}
    assert d.files_read == {"/proj/x.ts"}


def test_rework_detected_when_file_rewritten_in_later_session():
    # Same file written from scratch in two sessions of one thread = rebuild.
    s1 = _session("build", when=datetime(2026, 6, 3), written=["/proj/auth.ts"], tokens=80000, slug="auth-feature")
    s2 = _session("rebuild", when=datetime(2026, 6, 10), written=["/proj/auth.ts"], tokens=50000, slug="auth-feature")
    threads = cluster_sessions([build_digest(s1), build_digest(s2)])
    assert len(threads) == 1
    rw = detect_rework(threads[0])
    assert rw is not None
    assert "auth.ts" in rw.rewritten_files
    # The earlier (abandoned) build's tokens are the estimated waste.
    assert rw.wasted_tokens == 80000
    assert rw.abandoned_session_ids == ["build"]


def test_no_rework_for_incremental_edits():
    s1 = _session("a", when=datetime(2026, 6, 3), written=["/proj/auth.ts"])
    s2 = _session("b", when=datetime(2026, 6, 4), edited=["/proj/auth.ts"])  # edit, not rewrite
    threads = cluster_sessions([build_digest(s1), build_digest(s2)])
    assert detect_rework(threads[0]) is None
