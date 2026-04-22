"""Aggregate session statistics."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from claudestat.pricing import estimate_cost, price_for
from claudestat.session import SessionEntry, parse_session

SUBAGENT_TOOLS = {"Task", "Agent", "TaskCreate"}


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
    subagent_calls: int = 0
    subagent_cost: float = 0.0

    @property
    def duration(self) -> timedelta | None:
        if self.session_start and self.session_end:
            return self.session_end - self.session_start
        return None

    @property
    def context_pct_of_1m(self) -> float:
        return self.current_context_tokens / 1_000_000 * 100

    def cost_breakdown(self) -> dict[str, float]:
        """Dollar share by pricing category, using the dominant model's rates."""
        model = next(iter(self.model_breakdown), "claude-opus-4-7")
        r = price_for(model)
        return {
            "input": self.total_input_tokens / 1_000_000 * r.input_per_mtok,
            "output": self.total_output_tokens / 1_000_000 * r.output_per_mtok,
            "cache_write": self.total_cache_creation_tokens / 1_000_000 * r.cache_write_per_mtok,
            "cache_read": self.total_cache_read_tokens / 1_000_000 * r.cache_read_per_mtok,
        }

    @property
    def cost_tier(self) -> str:
        """Rough tier label for color-coding: light < $5, medium < $50, heavy otherwise."""
        if self.total_cost < 5:
            return "light"
        if self.total_cost < 50:
            return "medium"
        return "heavy"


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
        sub_in_turn = sum(1 for t in entry.tool_calls if t in SUBAGENT_TOOLS)
        if sub_in_turn:
            stats.subagent_calls += sub_in_turn
            n_tools = max(len(entry.tool_calls), 1)
            stats.subagent_cost += action.cost * sub_in_turn / n_tools
        if stats.session_start is None:
            stats.session_start = entry.timestamp
        stats.session_end = entry.timestamp
        last_entry = entry

    if last_entry:
        stats.current_context_tokens = last_entry.total_context_at_call

    stats.actions.reverse()  # most recent first
    return stats
