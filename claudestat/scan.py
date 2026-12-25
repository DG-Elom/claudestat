"""Cross-session scan: find files that are read again and again."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from claudestat.pricing import cost_of
from claudestat.session import parse_session, projects_root, tool_result_tokens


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


def _session_of(root: Path, file: Path) -> tuple[str, str]:
    """(project, session id) of a transcript; a subagent belongs to the session that started it."""
    parts = file.relative_to(root).parts
    return parts[0], parts[1].removesuffix(".jsonl") if len(parts) > 1 else file.stem


def scan_projects(projects_dir: Path | None = None, min_repeats: int = 2) -> ScanReport:
    """Walk every transcript, subagents included, and list the files read more than once.

    The waste of a repeated read is the price of putting its result into the context once more. What it costs
    afterwards, when the conversation is read back from the cache, is not counted: this is a lower bound.
    """
    root = projects_dir or projects_root()
    report = ScanReport()
    if not root.is_dir():
        return report

    files = sorted(root.rglob("*.jsonl"), key=lambda p: (p.stat().st_mtime, str(p)))
    owners = {f: _session_of(root, f) for f in files}
    report.projects_scanned = len({project for project, _ in owners.values()})
    report.sessions_scanned = len(set(owners.values()))

    counts: Counter[str] = Counter()
    waste: dict[str, float] = defaultdict(float)
    sessions: dict[str, set[str]] = defaultdict(set)
    billed: set[str] = set()  # a branched or forked session starts with a copy of the first one

    for f in files:
        sizes = tool_result_tokens(f)
        for entry in parse_session(f):
            if entry.message_id:
                if entry.message_id in billed:
                    continue
                billed.add(entry.message_id)
            report.total_cost += entry.cost.total
            one_hour = entry.cache_creation_1h_tokens > 0
            for tool, args, call_id in zip(entry.tool_calls, entry.tool_inputs, entry.tool_ids):
                path = args.get("file_path") if tool == "Read" else None
                if not isinstance(path, str) or not path:
                    continue
                report.total_reads += 1
                if counts[path]:
                    size = sizes.get(call_id, 0)
                    waste[path] += cost_of(
                        entry.model,
                        cache_creation_tokens=size,
                        cache_creation_1h_tokens=size if one_hour else 0,
                    ).total
                counts[path] += 1
                sessions[path].add(owners[f][1])

    report.redundant_reads = sorted(
        (RedundantRead(p, n, waste[p], sessions[p]) for p, n in counts.items() if n >= min_repeats),
        key=lambda r: (-r.estimated_waste, -r.count, r.path),
    )
    return report
