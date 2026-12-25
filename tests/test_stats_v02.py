import json
import shutil
from pathlib import Path

import pytest

from claudestat.stats import SUBAGENT_TOOLS, compute_stats


FIXTURES = Path(__file__).parent / "fixtures"


def test_cost_breakdown_sums_to_total(tmp_path: Path):
    target = tmp_path / "s.jsonl"
    shutil.copy(FIXTURES / "sample_session.jsonl", target)
    stats = compute_stats(target)
    breakdown = stats.cost_breakdown()
    assert abs(sum(breakdown.values()) - stats.total_cost) < 1e-6
    assert set(breakdown) == {"input", "output", "cache_write", "cache_read", "web_search"}


def test_each_request_is_priced_with_its_own_model(tmp_path: Path):
    target = tmp_path / "s.jsonl"
    lines = [
        {
            "type": "assistant",
            "message": {"id": f"m{n}", "model": model, "content": [], "usage": {"output_tokens": 1_000_000}},
        }
        for n, model in enumerate(["claude-haiku-4-5-20251001", "claude-opus-5-6"])
    ]
    target.write_text("".join(json.dumps(x) + "\n" for x in lines))
    stats = compute_stats(target)
    assert stats.cost_breakdown()["output"] == pytest.approx(5 + 20)
    assert stats.duration is None  # no timestamp in these lines
    assert stats.context_window == 1_000_000


def test_cost_tier_thresholds(tmp_path: Path):
    light = tmp_path / "light.jsonl"
    entry = {
        "type": "assistant",
        "timestamp": "2026-04-22T10:00:00.000Z",
        "message": {
            "model": "claude-opus-4-7",
            "role": "assistant",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {
                "input_tokens": 10,
                "output_tokens": 10,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            },
        },
    }
    light.write_text(json.dumps(entry) + "\n")
    assert compute_stats(light).cost_tier == "light"


def test_subagents_are_priced_from_their_own_transcripts(tmp_path: Path):
    target = tmp_path / "sub.jsonl"
    shutil.copy(FIXTURES / "scan_session_b.jsonl", target)
    alone = compute_stats(target)
    assert (alone.subagent_calls, alone.subagent_count, alone.subagent_cost) == (1, 0, 0)

    agent = tmp_path / "sub" / "subagents" / "agent-1.jsonl"
    agent.parent.mkdir(parents=True)
    shutil.copy(FIXTURES / "sample_session.jsonl", agent)
    stats = compute_stats(target)
    assert stats.subagent_count == 1
    assert stats.subagent_cost == pytest.approx(compute_stats(agent).total_cost)
    assert stats.total_cost == pytest.approx(alone.total_cost + stats.subagent_cost)
    # The context and the list of actions stay those of the main conversation
    assert stats.current_context_tokens == alone.current_context_tokens
    assert len(stats.actions) == len(alone.actions)


def test_turns_of_a_subagent_inside_the_session_file(tmp_path: Path):
    target = tmp_path / "old.jsonl"
    text = (FIXTURES / "sample_session.jsonl").read_text()
    target.write_text(text + text.splitlines()[-1].replace('"type":"assistant"', '"type":"assistant","isSidechain":true', 1))
    stats = compute_stats(target)
    assert stats.subagent_cost > 0
    assert len(stats.actions) == 3


def test_todo_list_tool_is_not_a_subagent():
    assert "TaskCreate" not in SUBAGENT_TOOLS
