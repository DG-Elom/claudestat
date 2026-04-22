"""Cross-session scan: detect files read redundantly across sessions."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from claudestat.pricing import estimate_cost
from claudestat.session import parse_session


@dataclass
class RedundantRead:
    path: str
    count: int
    estimated_waste: float
    sessions: set[str] = field(default_factory=set)


@dataclass
class ScanReport:
    projects_scanned: int = 0
    sessions_scanned: int = 0
    total_reads: int = 0
    total_cost: float = 0.0
    redundant_reads: list[RedundantRead] = field(default_factory=list)

    @property
    def redundant_count(self) -> int:
        return sum(r.count - 1 for r in self.redundant_reads)

    @property
    def total_waste(self) -> float:
        return sum(r.estimated_waste for r in self.redundant_reads)


def scan_projects(projects_dir: Path | None = None, min_repeats: int = 2) -> ScanReport:
    """Walk every project's session files and surface files read more than once."""
    if projects_dir is None:
        projects_dir = Path.home() / ".claude" / "projects"

    report = ScanReport()
    if not projects_dir.exists():
        return report

    session_files = [
        p
        for p in projects_dir.rglob("*.jsonl")
        if "subagents" not in p.parts
    ]
    report.projects_scanned = len({p.parent for p in session_files})
    report.sessions_scanned = len(session_files)

    # For each file path, track (count, estimated waste, sessions)
    read_counts: Counter[str] = Counter()
    read_waste: dict[str, float] = defaultdict(float)
    read_sessions: dict[str, set[str]] = defaultdict(set)
    first_seen: set[str] = set()

    for sf in session_files:
        session_id = sf.stem
        for entry in parse_session(sf):
            entry_cost = estimate_cost(
                entry.model,
                entry.input_tokens,
                entry.output_tokens,
                entry.cache_creation_tokens,
                entry.cache_read_tokens,
            )
            report.total_cost += entry_cost
            n_tools = max(len(entry.tool_calls), 1)
            per_tool_cost = entry_cost / n_tools

            for tool_name, tool_input in zip(entry.tool_calls, entry.tool_inputs):
                if tool_name != "Read":
                    continue
                path = tool_input.get("file_path", "") if isinstance(tool_input, dict) else ""
                if not path:
                    continue
                report.total_reads += 1
                read_counts[path] += 1
                read_sessions[path].add(session_id)
                # Charge the cost of the cache it pulled, only for re-reads
                if path in first_seen:
                    read_waste[path] += per_tool_cost
                else:
                    first_seen.add(path)

    for path, n in read_counts.most_common():
        if n < min_repeats:
            break
        report.redundant_reads.append(
            RedundantRead(
                path=path,
                count=n,
                estimated_waste=read_waste[path],
                sessions=read_sessions[path],
            )
        )
    return report
