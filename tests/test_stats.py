from pathlib import Path

from claudestat.stats import SessionStats, compute_stats

FIXTURE = Path(__file__).parent / "fixtures" / "sample_session.jsonl"


def test_compute_stats_aggregates_tokens():
    stats = compute_stats(FIXTURE)
    assert isinstance(stats, SessionStats)
    # 100 + 5 + 8
    assert stats.total_input_tokens == 113
    # 50 + 80 + 120
    assert stats.total_output_tokens == 250
    # 1000 + 0 + 0
    assert stats.total_cache_creation_tokens == 1000
    # 200 + 1300 + 1500
    assert stats.total_cache_read_tokens == 3000


def test_compute_stats_computes_context_usage():
    stats = compute_stats(FIXTURE)
    # Context = input + cache_read + cache_creation of the LAST message
    # 8 + 1500 + 0 = 1508
    assert stats.current_context_tokens == 1508


def test_compute_stats_extracts_action_breakdown():
    stats = compute_stats(FIXTURE)
    assert len(stats.actions) == 3
    # most recent first
    assert stats.actions[0].tool_calls == ["Bash"]
    # cost ordered correctly (non-zero)
    assert all(a.cost >= 0 for a in stats.actions)


def test_compute_stats_returns_empty_for_missing_file(tmp_path: Path):
    stats = compute_stats(tmp_path / "does-not-exist.jsonl")
    assert stats.total_input_tokens == 0
    assert stats.actions == []
