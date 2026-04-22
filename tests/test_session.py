from pathlib import Path

from claudestat.session import SessionEntry, find_active_session, parse_session


FIXTURE = Path(__file__).parent / "fixtures" / "sample_session.jsonl"


def test_parse_session_returns_only_assistant_entries():
    entries = list(parse_session(FIXTURE))
    assert len(entries) == 3
    assert all(isinstance(e, SessionEntry) for e in entries)


def test_parsed_entry_exposes_usage_fields():
    entries = list(parse_session(FIXTURE))
    first = entries[0]
    assert first.input_tokens == 100
    assert first.output_tokens == 50
    assert first.cache_creation_tokens == 1000
    assert first.cache_read_tokens == 200
    assert first.model == "claude-opus-4-7"


def test_parsed_entry_detects_tool_calls():
    entries = list(parse_session(FIXTURE))
    assert entries[0].tool_calls == []
    assert entries[1].tool_calls == ["Read"]
    assert entries[2].tool_calls == ["Bash"]


def test_find_active_session_picks_most_recent(tmp_path: Path):
    older = tmp_path / "old.jsonl"
    newer = tmp_path / "new.jsonl"
    older.write_text("{}\n")
    newer.write_text("{}\n")
    import os
    import time
    os.utime(older, (time.time() - 1000, time.time() - 1000))
    assert find_active_session(tmp_path) == newer


def test_find_active_session_returns_none_when_empty(tmp_path: Path):
    assert find_active_session(tmp_path) is None
