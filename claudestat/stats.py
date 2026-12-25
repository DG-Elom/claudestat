"""Aggregate session statistics."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from claudestat.pricing import Cost, context_window, is_known
from claudestat.session import SessionEntry, parse_session, subagent_files

# Tools that start a subagent. TaskCreate is not one of them: it adds a line to the to-do list.
SUBAGENT_TOOLS = {"Task", "Agent"}


@dataclass
class ActionStat:
    timestamp: datetime | None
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
            names = [t.removeprefix("mcp__").replace("__", ":") if t.startswith("mcp__") else t for t in self.tool_calls]
            counts = {t: names.count(t) for t in names}
            return " + ".join(t if n == 1 else f"{t} ×{n}" for t, n in counts.items())
        if self.text_snippet:
            return f"text: {self.text_snippet[:60]}"
        return "thinking"


@dataclass
class SessionStats:
    path: Path | None = None
    cwd: str = ""
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_creation_tokens: int = 0
    total_cache_read_tokens: int = 0
    cost: Cost = field(default_factory=Cost)
    current_context_tokens: int = 0
    current_model: str = ""
    session_start: datetime | None = None
    session_end: datetime | None = None
    actions: list[ActionStat] = field(default_factory=list)
    model_breakdown: dict[str, int] = field(default_factory=dict)
    subagent_calls: int = 0
    subagent_count: int = 0
    subagent_cost: float = 0.0

    @property
    def total_cost(self) -> float:
        """Main conversation and subagents."""
        return self.cost.total

    @property
    def duration(self) -> timedelta | None:
        if self.session_start and self.session_end:
            return self.session_end - self.session_start
        return None

    @property
    def context_window(self) -> int:
        return context_window(self.current_model, self.current_context_tokens)

    @property
    def context_pct(self) -> float:
        return self.current_context_tokens / self.context_window * 100

    @property
    def guessed_models(self) -> list[str]:
        """Models that are missing from the price table and were priced like the latest of their family."""
        return [m for m in self.model_breakdown if not is_known(m)]

    def cost_breakdown(self) -> dict[str, float]:
        """Dollars by pricing category, each request at the rates of its own model."""
        return self.cost.as_dict()

    @property
    def cost_tier(self) -> str:
        """Rough tier label for color-coding: light < $5, medium < $50, heavy otherwise."""
        if self.total_cost < 5:
            return "light"
        if self.total_cost < 50:
            return "medium"
        return "heavy"


def _entry_to_action(entry: SessionEntry) -> ActionStat:
    return ActionStat(
        timestamp=entry.timestamp,
        tool_calls=list(entry.tool_calls),
        text_snippet=entry.text_snippet,
        input_tokens=entry.input_tokens,
        output_tokens=entry.output_tokens,
        cache_creation_tokens=entry.cache_creation_tokens,
        cache_read_tokens=entry.cache_read_tokens,
        cost=entry.cost.total,
        model=entry.model,
    )


def _count(stats: SessionStats, entry: SessionEntry) -> None:
    stats.total_input_tokens += entry.input_tokens
    stats.total_output_tokens += entry.output_tokens
    stats.total_cache_creation_tokens += entry.cache_creation_tokens
    stats.total_cache_read_tokens += entry.cache_read_tokens
    stats.cost += entry.cost
    stats.model_breakdown[entry.model] = stats.model_breakdown.get(entry.model, 0) + 1


def compute_stats(path: Path) -> SessionStats:
    """Statistics of a session. Totals include its subagents, actions and context only the main conversation."""
    stats = SessionStats(path=path)
    for entry in parse_session(path):
        _count(stats, entry)
        # Older versions of Claude Code wrote the subagents' turns into the session file itself.
        if entry.sidechain:
            stats.subagent_cost += entry.cost.total
            continue
        stats.actions.append(_entry_to_action(entry))
        stats.subagent_calls += sum(t in SUBAGENT_TOOLS for t in entry.tool_calls)
        if entry.timestamp:
            stats.session_start = stats.session_start or entry.timestamp
            stats.session_end = entry.timestamp
        stats.current_context_tokens = entry.total_context_at_call
        stats.current_model = entry.model
        stats.cwd = entry.cwd or stats.cwd

    for sub in subagent_files(path):
        stats.subagent_count += 1
        for entry in parse_session(sub):
            _count(stats, entry)
            stats.subagent_cost += entry.cost.total

    stats.actions.reverse()  # most recent first
    return stats
