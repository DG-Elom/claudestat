import json
import os
import time
from pathlib import Path

import pytest

from claudestat.session import (
    SessionEntry,
    find_active_session,
    parse_session,
    project_dir_for_cwd,
    project_slug,
)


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
    os.utime(older, (time.time() - 1000, time.time() - 1000))
    assert find_active_session(tmp_path) == newer


def test_find_active_session_returns_none_when_empty(tmp_path: Path):
    assert find_active_session(tmp_path) is None


def _line(content: dict, usage: dict, **message) -> str:
    msg = {"id": "msg_1", "model": "claude-opus-5-6", "content": [content], "usage": usage, **message}
    return json.dumps({"type": "assistant", "timestamp": "2026-12-24T10:00:00.000Z", "message": msg}) + "\n"


def test_response_spread_over_several_lines_is_counted_once(tmp_path: Path):
    """Claude Code writes one line per content block and repeats the usage of the whole response on each."""
    f = tmp_path / "s.jsonl"
    partial = {"input_tokens": 3, "output_tokens": 1, "cache_read_input_tokens": 900}
    final = {
        "input_tokens": 3,
        "output_tokens": 210,
        "cache_read_input_tokens": 900,
        "cache_creation_input_tokens": 40,
        "cache_creation": {"ephemeral_1h_input_tokens": 40, "ephemeral_5m_input_tokens": 0},
    }
    f.write_text(
        _line({"type": "thinking", "thinking": "…"}, partial)
        + _line({"type": "text", "text": "Reading\n both files."}, final)
        + _line({"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/a"}}, final)
        + _line({"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "/b"}}, final)
        + _line({"type": "text", "text": "Next."}, final, id="msg_2"),
        encoding="utf-8",
    )
    first, second = parse_session(f)
    assert (first.output_tokens, first.cache_read_tokens, first.cache_creation_1h_tokens) == (210, 900, 40)
    assert first.tool_calls == ["Read", "Read"]
    assert first.text_snippet == "Reading both files."
    assert second.message_id == "msg_2"


def test_unreadable_lines_and_synthetic_messages_are_skipped(tmp_path: Path):
    f = tmp_path / "s.jsonl"
    usage = {"input_tokens": 0, "output_tokens": 0}
    f.write_text(
        "[]\n"
        + '{"type":"assistant","message":null}\n'
        + _line({"type": "text", "text": "API Error"}, usage, id="msg_0", model="<synthetic>")
        + _line({"type": "text", "text": "ok"}, {"input_tokens": 1})
        + '{"type":"assistant","mess',
        encoding="utf-8",
    )
    assert [e.text_snippet for e in parse_session(f)] == ["ok"]


def test_agent_transcripts_are_not_the_active_session(tmp_path: Path):
    (tmp_path / "s.jsonl").write_text("{}\n")
    (tmp_path / "agent-1.jsonl").write_text("{}\n")
    os.utime(tmp_path / "s.jsonl", (1, 1))
    assert find_active_session(tmp_path) == tmp_path / "s.jsonl"


@pytest.mark.parametrize(
    ("cwd", "slug"),
    [("/Users/me/my.app_v2", "-Users-me-my-app-v2"), ("/srv/été 1", "-srv--t--1")],
)
def test_project_slug_replaces_everything_but_letters_and_digits(cwd: str, slug: str):
    assert project_slug(Path(cwd)) == slug


def test_project_is_found_from_a_subfolder_and_a_custom_config_dir(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    repo = tmp_path / "my.repo"
    (repo / "src" / "deep").mkdir(parents=True)
    store = tmp_path / "config" / "projects" / project_slug(repo.resolve())
    store.mkdir(parents=True)
    (store / "s.jsonl").write_text("{}\n")
    assert project_dir_for_cwd(repo / "src" / "deep") == store


def test_very_long_project_paths_are_found(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "c"))
    cwd = tmp_path / ("a" * 120) / ("b" * 120)
    store = tmp_path / "c" / "projects" / (project_slug(cwd.resolve())[:200] + "-1x2y3z")
    store.mkdir(parents=True)
    (store / "s.jsonl").write_text("{}\n")
    assert project_dir_for_cwd(cwd) == store
