"""claudestat CLI — see your own Claude Code usage."""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from claudestat import __version__
from claudestat.session import find_active_session, project_dir_for_cwd
from claudestat.stats import SessionStats, compute_stats


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def _fmt_cost(c: float) -> str:
    if c >= 1:
        return f"${c:,.2f}"
    if c >= 0.01:
        return f"${c:.3f}"
    return f"${c:.4f}"


def _fmt_duration(d: timedelta | None) -> str:
    if d is None:
        return "—"
    total = int(d.total_seconds())
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}min"
    if m:
        return f"{m}min {s:02d}s"
    return f"{s}s"


def _context_bar(pct: float, width: int = 20) -> str:
    pct = max(0.0, min(100.0, pct))
    filled = int(round(pct / 100 * width))
    return "█" * filled + "░" * (width - filled)


def _render(stats: SessionStats, top: int) -> Panel:
    ctx_pct = stats.context_pct_of_1m
    bar = _context_bar(ctx_pct)
    ctx_color = "green" if ctx_pct < 40 else "yellow" if ctx_pct < 75 else "red"

    header = Table.grid(padding=(0, 2))
    header.add_column(style="dim")
    header.add_column()
    header.add_row(
        "Context",
        Text.from_markup(
            f"[{ctx_color}]{bar}[/] {_fmt_tokens(stats.current_context_tokens)} "
            f"/ 1M  ([{ctx_color}]{ctx_pct:.1f}%[/])"
        ),
    )
    header.add_row(
        "Cost",
        f"{_fmt_cost(stats.total_cost)}  ·  {_fmt_duration(stats.duration)}",
    )
    header.add_row(
        "Tokens",
        f"in {_fmt_tokens(stats.total_input_tokens)}  ·  "
        f"out {_fmt_tokens(stats.total_output_tokens)}  ·  "
        f"cache-read {_fmt_tokens(stats.total_cache_read_tokens)}  ·  "
        f"cache-new {_fmt_tokens(stats.total_cache_creation_tokens)}",
    )
    if stats.model_breakdown:
        models = "  ".join(f"{m}×{n}" for m, n in stats.model_breakdown.items())
        header.add_row("Models", models)

    actions_table = Table(
        title="Recent actions (most recent first)",
        title_style="bold",
        show_header=True,
        header_style="dim",
        show_lines=False,
        pad_edge=False,
    )
    actions_table.add_column("time", style="dim", no_wrap=True)
    actions_table.add_column("action")
    actions_table.add_column("cost", justify="right")
    actions_table.add_column("out", justify="right")
    actions_table.add_column("ctx-read", justify="right")

    for a in stats.actions[:top]:
        ts = a.timestamp.strftime("%H:%M:%S") if a.timestamp.year > 1 else "—"
        actions_table.add_row(
            ts,
            a.label,
            _fmt_cost(a.cost),
            _fmt_tokens(a.output_tokens),
            _fmt_tokens(a.cache_read_tokens),
        )

    body = Table.grid()
    body.add_row(header)
    body.add_row("")
    body.add_row(actions_table)

    title = f"claudestat v{__version__}"
    if stats.path:
        title += f" — {stats.path.stem[:8]}… @ {Path.cwd()}"
    return Panel(body, title=title, title_align="left", border_style="cyan")


def _stats_to_dict(stats: SessionStats) -> dict:
    return {
        "session_file": str(stats.path) if stats.path else None,
        "tokens": {
            "input": stats.total_input_tokens,
            "output": stats.total_output_tokens,
            "cache_creation": stats.total_cache_creation_tokens,
            "cache_read": stats.total_cache_read_tokens,
        },
        "cost_usd": round(stats.total_cost, 4),
        "current_context_tokens": stats.current_context_tokens,
        "context_pct_of_1m": round(stats.context_pct_of_1m, 3),
        "duration_seconds": int(stats.duration.total_seconds()) if stats.duration else None,
        "models": stats.model_breakdown,
        "actions": [
            {
                "timestamp": a.timestamp.isoformat(),
                "label": a.label,
                "tool_calls": a.tool_calls,
                "tokens": {
                    "input": a.input_tokens,
                    "output": a.output_tokens,
                    "cache_creation": a.cache_creation_tokens,
                    "cache_read": a.cache_read_tokens,
                },
                "cost_usd": round(a.cost, 6),
                "model": a.model,
            }
            for a in stats.actions
        ],
    }


@click.command()
@click.option("--cwd", type=click.Path(path_type=Path), default=None, help="Override project cwd (default: current)")
@click.option("--session", "session_id", default=None, help="Explicit session UUID")
@click.option("--top", default=10, show_default=True, help="Number of recent actions to show")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of a rendered panel")
@click.version_option(__version__, prog_name="claudestat")
def main(cwd: Path | None, session_id: str | None, top: int, as_json: bool) -> None:
    """Show token/cost proprioception for the current Claude Code session."""
    project_dir = project_dir_for_cwd(cwd)
    if session_id:
        session_path: Path | None = project_dir / f"{session_id}.jsonl"
        if not session_path.exists():
            click.echo(f"No session file at {session_path}", err=True)
            sys.exit(1)
    else:
        session_path = find_active_session(project_dir)
        if session_path is None:
            click.echo(f"No session files found in {project_dir}", err=True)
            sys.exit(1)

    stats = compute_stats(session_path)

    if as_json:
        click.echo(json.dumps(_stats_to_dict(stats), indent=2))
        return

    console = Console()
    console.print(_render(stats, top=top))


if __name__ == "__main__":
    main()
