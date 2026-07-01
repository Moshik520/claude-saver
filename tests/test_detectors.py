from claude_saver.detectors import run_detectors
from claude_saver.detectors.duplicate_reads import DuplicateReadsDetector
from claude_saver.detectors.cache_busting import CacheBustingDetector
from claude_saver.detectors.high_churn import HighChurnDetector
from claude_saver.models import Session, TokenUsage, ToolEvent, Turn


def _read(path, size):
    return ToolEvent(name="Read", input={"file_path": path}, result_size=size)


def _edit(path):
    return ToolEvent(name="Edit", input={"file_path": path})


def test_duplicate_reads_flags_repeated_file():
    s = Session(
        session_id="s1",
        turns=[
            Turn(index=0, role="assistant", model="claude-haiku-4-5",
                 tools=[_read("/proj/a.py", 4000), _read("/proj/a.py", 4000)]),
        ],
    )
    findings = DuplicateReadsDetector().detect(s)
    assert len(findings) == 1
    assert findings[0].category == "redundant_reads"
    assert findings[0].wasted_tokens == 1000  # second 4000-char read ≈ 1000 tokens


def test_duplicate_reads_ignores_single_read():
    s = Session(session_id="s2", turns=[
        Turn(index=0, role="assistant", tools=[_read("/proj/a.py", 4000)]),
    ])
    assert DuplicateReadsDetector().detect(s) == []


def test_duplicate_reads_ignores_reread_after_edit():
    # Read, Edit, Read of the same file: the file changed, so the second read is
    # justified (it sees new content) and must NOT be flagged as waste.
    s = Session(session_id="s5", turns=[
        Turn(index=0, role="assistant", model="claude-haiku-4-5",
             tools=[_read("/proj/a.py", 4000), _edit("/proj/a.py"), _read("/proj/a.py", 4000)]),
    ])
    assert DuplicateReadsDetector().detect(s) == []


def test_duplicate_reads_flags_only_unchanged_rereads():
    # Read, Read (waste), Edit, Read (justified): only the 2nd read is redundant.
    s = Session(session_id="s6", turns=[
        Turn(index=0, role="assistant", model="claude-haiku-4-5", tools=[
            _read("/proj/a.py", 4000), _read("/proj/a.py", 4000),
            _edit("/proj/a.py"), _read("/proj/a.py", 4000),
        ]),
    ])
    findings = DuplicateReadsDetector().detect(s)
    assert len(findings) == 1
    assert findings[0].wasted_tokens == 1000  # only the one unchanged re-read
    assert findings[0].meta["count"] == 1
    assert findings[0].meta["total_reads"] == 3


def test_high_churn_flags_heavily_edited_file():
    tools = [ToolEvent(name="Edit", input={"file_path": "/proj/app.js",
                                            "new_string": "x" * 400}) for _ in range(40)]
    s = Session(session_id="c1", turns=[
        Turn(index=0, role="assistant", model="claude-opus-4-7", tools=tools),
    ])
    findings = HighChurnDetector().detect(s)
    assert len(findings) == 1
    assert findings[0].category == "high_churn"
    assert findings[0].meta["edits"] == 40
    assert findings[0].is_estimate is True


def test_high_churn_ignores_normal_edit_count():
    tools = [ToolEvent(name="Edit", input={"file_path": "/proj/app.js",
                                            "new_string": "x" * 400}) for _ in range(10)]
    s = Session(session_id="c2", turns=[Turn(index=0, role="assistant", tools=tools)])
    assert HighChurnDetector().detect(s) == []


def test_cache_busting_flags_model_switch():
    s = Session(session_id="s3", turns=[
        Turn(index=0, role="assistant", model="claude-haiku-4-5",
             usage=TokenUsage(cache_read_input_tokens=5000)),
        Turn(index=1, role="assistant", model="claude-opus-4-7",
             usage=TokenUsage(cache_creation_input_tokens=20000)),
    ])
    findings = CacheBustingDetector().detect(s)
    assert len(findings) == 1
    assert findings[0].wasted_tokens == 20000


def test_prompt_vagueness_heuristic():
    from claude_saver.macro.prompt_review import is_vague
    # Short, no concrete anchor → vague.
    assert is_vague("לא עובד")
    assert is_vague("עדיין ריק")
    assert is_vague("כן תבנה")
    # Has a concrete anchor (file / code / Hebrew noun) or is long → not vague.
    assert not is_vague("הכפתור ב-popup.js לא מגיב")
    assert not is_vague("content.js מחזיר null")
    assert not is_vague(
        "אני רוצה לבנות תוסף כרום שממפה משרות לינקדאין לפי הפרופיל שלי ומחליט התאמה"
    )


def test_registry_runs_without_error():
    s = Session(session_id="s4", turns=[Turn(index=0, role="user", text="hi")])
    assert run_detectors(s) == []
