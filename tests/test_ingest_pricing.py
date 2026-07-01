import json

from claude_saver.ingest.session_builder import load_session_from_path
from claude_saver.models import TokenUsage
from claude_saver.pricing import cost_usd, rates_for


def test_rates_match_model_family():
    assert rates_for("claude-opus-4-7").input == 5.0
    assert rates_for("claude-sonnet-4-6").input == 3.0
    assert rates_for("claude-haiku-4-5-20251001").input == 1.0
    assert rates_for("claude-fable-5").output == 50.0
    assert rates_for("something-unknown").input == 3.0  # default


def test_cost_usd_includes_cache_tiers():
    u = TokenUsage(
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cache_read_input_tokens=1_000_000,
        ephemeral_5m_input_tokens=1_000_000,
    )
    # opus: 5 (input) + 25 (output) + 0.5 (cache read) + 6.25 (5m write) = 36.75
    assert abs(cost_usd(u, "claude-opus-4-7") - 36.75) < 1e-9


def test_session_builder_parses_jsonl(tmp_path):
    lines = [
        {"type": "user", "sessionId": "x", "cwd": "/proj", "slug": "demo",
         "timestamp": "2026-06-01T10:00:00.000Z",
         "message": {"role": "user", "content": "fix the bug"}},
        {"type": "assistant", "sessionId": "x",
         "timestamp": "2026-06-01T10:00:05.000Z",
         "message": {"role": "assistant", "model": "claude-opus-4-7",
                     "content": [
                         {"type": "text", "text": "ok"},
                         {"type": "tool_use", "id": "t1", "name": "Read",
                          "input": {"file_path": "/proj/a.py"}},
                     ],
                     "usage": {"input_tokens": 10, "output_tokens": 5,
                               "cache_read_input_tokens": 2000,
                               "cache_creation": {"ephemeral_1h_input_tokens": 500}}}},
        {"type": "user", "sessionId": "x",
         "timestamp": "2026-06-01T10:00:06.000Z",
         "message": {"role": "user", "content": [
             {"type": "tool_result", "tool_use_id": "t1", "content": "x" * 400}]}},
    ]
    p = tmp_path / "x.jsonl"
    p.write_text("\n".join(json.dumps(o) for o in lines), encoding="utf-8")

    s = load_session_from_path(p)
    assert s is not None
    assert s.first_user_prompt == "fix the bug"
    assert s.models_used == ["claude-opus-4-7"]
    assert s.usage.cache_read_input_tokens == 2000
    assert s.usage.ephemeral_1h_input_tokens == 500
    # tool result size attached back to the Read tool call
    tool = s.all_tools[0]
    assert tool.name == "Read" and tool.result_size == 400
