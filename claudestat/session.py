"""Parse Claude Code session .jsonl files."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator


@dataclass
class SessionEntry:
    timestamp: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    tool_calls: list[str] = field(default_factory=list)
    tool_inputs: list[dict] = field(default_factory=list)
    text_snippet: str = ""
    cwd: str = ""

    @property
    def total_context_at_call(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_creation_tokens


def parse_session(path: Path) -> Iterator[SessionEntry]:
    if not path.exists():
        return
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            if raw.get("type") != "assistant":
                continue
            msg = raw.get("message") or {}
            usage = msg.get("usage") or {}
            if not usage:
                continue

            content = msg.get("content") or []
            tool_calls = [c.get("name", "") for c in content if c.get("type") == "tool_use"]
            tool_inputs = [c.get("input") or {} for c in content if c.get("type") == "tool_use"]
            text_snippet = ""
            for c in content:
                if c.get("type") == "text":
                    text_snippet = c.get("text", "")[:120]
                    break

            ts_raw = raw.get("timestamp") or ""
            try:
                ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                ts = datetime.min

            yield SessionEntry(
                timestamp=ts,
                model=msg.get("model", "unknown"),
                input_tokens=int(usage.get("input_tokens", 0) or 0),
                output_tokens=int(usage.get("output_tokens", 0) or 0),
                cache_creation_tokens=int(usage.get("cache_creation_input_tokens", 0) or 0),
                cache_read_tokens=int(usage.get("cache_read_input_tokens", 0) or 0),
                tool_calls=tool_calls,
                tool_inputs=tool_inputs,
                text_snippet=text_snippet,
                cwd=raw.get("cwd", ""),
            )


def find_active_session(project_dir: Path) -> Path | None:
    if not project_dir.exists():
        return None
    candidates = sorted(
        project_dir.glob("*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def project_dir_for_cwd(cwd: Path | str | None = None) -> Path:
    """Map a cwd to the Claude Code project directory."""
    cwd_path = Path(cwd).resolve() if cwd else Path.cwd().resolve()
    slug = str(cwd_path).replace("/", "-")
    return Path.home() / ".claude" / "projects" / slug
