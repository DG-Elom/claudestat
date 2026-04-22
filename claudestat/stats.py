"""Aggregate session statistics."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from claudestat.pricing import estimate_cost
from claudestat.session import SessionEntry, parse_session


@dataclass
class ActionStat:
    timestamp: datetime
    tool_calls: list[str]
    text_snippet: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    cost: float
    model: str

    @property
    def label(self) -> str:
        if self.tool_calls:
            return " + ".join(self.tool_calls)
        if self.text_snippet:
            return f"text: {self.text_snippet[:60]}"
        return "thinking/other"


@dataclass
class SessionStats:
    path: Path | None = None
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_creation_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_cost: float = 0.0
    current_context_tokens: int = 0
    session_start: datetime | None = None
    session_end: datetime | None = None
    actions: list[ActionStat] = field(default_factory=list)
    model_breakdown: dict[str, int] = field(default_factory=dict)

    @property
    def duration(self) -> timedelta | None:
        if self.session_start and self.session_end:
            return self.session_end - self.session_start
        return None

    @property
    def context_pct_of_1m(self) -> float:
        return self.current_context_tokens / 1_000_000 * 100


def _entry_to_action(entry: SessionEntry) -> ActionStat:
    cost = estimate_cost(
        entry.model,
        entry.input_tokens,
        entry.output_tokens,
        entry.cache_creation_tokens,
        entry.cache_read_tokens,
    )
    return ActionStat(
        timestamp=entry.timestamp,
        tool_calls=list(entry.tool_calls),
        text_snippet=entry.text_snippet,
        input_tokens=entry.input_tokens,
        output_tokens=entry.output_tokens,
        cache_creation_tokens=entry.cache_creation_tokens,
        cache_read_tokens=entry.cache_read_tokens,
        cost=cost,
        model=entry.model,
    )


def compute_stats(path: Path) -> SessionStats:
    stats = SessionStats(path=path)
    if not path.exists():
        return stats

    last_entry: SessionEntry | None = None
    for entry in parse_session(path):
        action = _entry_to_action(entry)
        stats.actions.append(action)
        stats.total_input_tokens += entry.input_tokens
        stats.total_output_tokens += entry.output_tokens
        stats.total_cache_creation_tokens += entry.cache_creation_tokens
        stats.total_cache_read_tokens += entry.cache_read_tokens
        stats.total_cost += action.cost
        stats.model_breakdown[entry.model] = (
            stats.model_breakdown.get(entry.model, 0) + 1
        )
        if stats.session_start is None:
            stats.session_start = entry.timestamp
        stats.session_end = entry.timestamp
        last_entry = entry

    if last_entry:
        stats.current_context_tokens = last_entry.total_context_at_call

    stats.actions.reverse()  # most recent first
    return stats
