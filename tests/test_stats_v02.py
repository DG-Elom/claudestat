import json
import shutil
from pathlib import Path

from claudestat.stats import compute_stats


FIXTURES = Path(__file__).parent / "fixtures"


def test_cost_breakdown_sums_to_total(tmp_path: Path):
    target = tmp_path / "s.jsonl"
    shutil.copy(FIXTURES / "sample_session.jsonl", target)
    stats = compute_stats(target)
    breakdown = stats.cost_breakdown()
    assert abs(sum(breakdown.values()) - stats.total_cost) < 1e-6
    # All 4 buckets present
    assert set(breakdown) == {"input", "output", "cache_write", "cache_read"}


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


def test_subagent_detection(tmp_path: Path):
    target = tmp_path / "sub.jsonl"
    shutil.copy(FIXTURES / "scan_session_b.jsonl", target)
    stats = compute_stats(target)
    assert stats.subagent_calls == 1
    assert stats.subagent_cost > 0
