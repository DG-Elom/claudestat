"""Find and parse Claude Code session .jsonl files."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from claudestat.pricing import Cost, cost_of

# Rough length of a token in a file or a command output, used only for the size of tool results.
CHARS_PER_TOKEN = 3.5
IMAGE_TOKENS = 1_500


@dataclass
class SessionEntry:
    """One API response. Claude Code may spread it over several lines of the file."""

    timestamp: datetime | None
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    cache_creation_1h_tokens: int = 0
    web_searches: int = 0
    fast: bool = False
    us_only: bool = False
    tool_calls: list[str] = field(default_factory=list)
    tool_inputs: list[dict] = field(default_factory=list)
    tool_ids: list[str] = field(default_factory=list)
    text_snippet: str = ""
    cwd: str = ""
    message_id: str = ""
    sidechain: bool = False

    @property
    def total_context_at_call(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_creation_tokens

    @property
    def cost(self) -> Cost:
        return cost_of(
            self.model,
            self.input_tokens,
            self.output_tokens,
            self.cache_creation_tokens,
            self.cache_read_tokens,
            self.cache_creation_1h_tokens,
            self.web_searches,
            self.fast,
            self.us_only,
        )


def _int(value: object) -> int:
    return int(value) if isinstance(value, (int, float)) else 0


def _timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.astimezone()


def _lines(path: Path) -> Iterator[dict]:
    if not path.exists():
        return
    # The last line can be half written while the session runs.
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(raw, dict):
                yield raw


def _blocks(message: dict) -> list[dict]:
    content = message.get("content")
    return [c for c in content if isinstance(c, dict)] if isinstance(content, list) else []


def _set_usage(entry: SessionEntry, usage: dict) -> None:
    entry.input_tokens = _int(usage.get("input_tokens"))
    entry.output_tokens = _int(usage.get("output_tokens"))
    entry.cache_creation_tokens = _int(usage.get("cache_creation_input_tokens"))
    entry.cache_read_tokens = _int(usage.get("cache_read_input_tokens"))
    entry.cache_creation_1h_tokens = _int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens"))
    entry.web_searches = _int((usage.get("server_tool_use") or {}).get("web_search_requests"))
    entry.fast = usage.get("speed") == "fast"
    entry.us_only = usage.get("inference_geo") == "us"


def parse_session(path: Path) -> Iterator[SessionEntry]:
    """Yield one entry per API response, in the order of the file.

    Claude Code writes one line per content block (thinking, text, tool call), and each of them repeats the
    `usage` of the whole response. Counting lines would bill the same response several times.
    """
    entries: dict[str, SessionEntry] = {}
    for n, raw in enumerate(_lines(path)):
        msg = raw.get("message")
        if raw.get("type") != "assistant" or not isinstance(msg, dict):
            continue
        usage = msg.get("usage")
        # `<synthetic>` marks messages that Claude Code wrote itself, such as an error notice.
        if not isinstance(usage, dict) or not usage or msg.get("model") == "<synthetic>":
            continue

        key = str(msg.get("id") or raw.get("requestId") or f"line-{n}")
        entry = entries.get(key)
        if entry is None:
            entry = entries[key] = SessionEntry(
                timestamp=_timestamp(raw.get("timestamp")),
                model=str(msg.get("model") or "unknown"),
                input_tokens=0,
                output_tokens=0,
                cache_creation_tokens=0,
                cache_read_tokens=0,
                cwd=str(raw.get("cwd") or ""),
                message_id=str(msg.get("id") or ""),
                sidechain=bool(raw.get("isSidechain")),
            )
        # Counters only grow while a response streams: the last line is the final one.
        _set_usage(entry, usage)
        for c in _blocks(msg):
            if c.get("type") == "tool_use" and (not c.get("id") or c["id"] not in entry.tool_ids):
                entry.tool_calls.append(str(c.get("name") or "?"))
                entry.tool_inputs.append(c["input"] if isinstance(c.get("input"), dict) else {})
                entry.tool_ids.append(str(c.get("id") or ""))
            elif c.get("type") == "text" and not entry.text_snippet:
                entry.text_snippet = " ".join(str(c.get("text") or "").split())[:120]
    yield from entries.values()


def tool_result_tokens(path: Path) -> dict[str, int]:
    """Approximate size of each tool result, by tool call id."""
    sizes: dict[str, int] = {}
    for raw in _lines(path):
        msg = raw.get("message")
        if raw.get("type") != "user" or not isinstance(msg, dict):
            continue
        for c in _blocks(msg):
            if c.get("type") != "tool_result":
                continue
            body, images = c.get("content"), 0
            if isinstance(body, list):
                parts = [b for b in body if isinstance(b, dict)]
                images = sum(b.get("type") == "image" for b in parts)
                body = "".join(str(b.get("text") or "") for b in parts)
            sizes[str(c.get("tool_use_id"))] = round(len(str(body or "")) / CHARS_PER_TOKEN) + images * IMAGE_TOKENS
    return sizes


def subagent_files(session: Path) -> list[Path]:
    """Transcripts of the subagents of a session: `<session-id>/subagents/**/agent-*.jsonl`."""
    return sorted((session.with_suffix("") / "subagents").rglob("*.jsonl"))


def find_active_session(project_dir: Path) -> Path | None:
    """Most recently written session of a project."""
    if not project_dir.is_dir():
        return None
    files = [p for p in project_dir.glob("*.jsonl") if not p.name.startswith("agent-")]
    return max(files, key=lambda p: p.stat().st_mtime, default=None)


def projects_root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base).expanduser() if base else Path.home() / ".claude") / "projects"


def project_slug(cwd: Path) -> str:
    """Directory name of a project: every character other than a letter or a digit becomes a dash."""
    return re.sub(r"[^a-zA-Z0-9]", "-", str(cwd))


def _existing_dir(root: Path, cwd: Path) -> Path | None:
    slug = project_slug(cwd)
    if len(slug) <= 200:
        return root / slug if (root / slug).is_dir() else None
    # Longer names are cut at 200 characters and end with a hash that only Claude Code can compute.
    return next((p for p in sorted(root.glob(f"{slug[:200]}*")) if p.is_dir()), None)


def project_dir_for_cwd(cwd: Path | str | None = None) -> Path:
    """Claude Code directory of a project. From a subfolder, the closest parent that has sessions is used."""
    path = Path(cwd).resolve() if cwd else Path.cwd().resolve()
    root = projects_root()
    named = os.environ.get("CLAUDE_CODE_PROJECT_DIR_NAME")
    if named and os.environ.get("CLAUDE_CONFIG_DIR") and (root / named).is_dir():
        return root / named
    for p in (path, *path.parents):
        found = _existing_dir(root, p)
        if found and find_active_session(found):
            return found
    return root / project_slug(path)
