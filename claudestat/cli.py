"""claudestat CLI — see your own Claude Code usage."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

import click
from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from claudestat import __version__
from claudestat.scan import ScanReport, scan_projects
from claudestat.session import find_active_session, project_dir_for_cwd, projects_root
from claudestat.stats import SessionStats, compute_stats


def _fmt_tokens(n: int) -> str:
    if n >= 999_950:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def _plural(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def _fmt_window(n: int) -> str:
    return f"{n // 1_000_000}M" if n % 1_000_000 == 0 else f"{n // 1_000}k"


def _fmt_cost(c: float) -> str:
    if c >= 1:
        return f"${c:,.2f}"
    if c >= 0.01:
        return f"${c:.3f}"
    return f"${c:.4f}" if c else "$0"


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


def _tier_color(tier: str) -> str:
    return {"light": "green", "medium": "yellow", "heavy": "red"}.get(tier, "white")


CATEGORIES = (
    ("cache-read", "cache_read"),
    ("cache-write", "cache_write"),
    ("output", "output"),
    ("input", "input"),
    ("web search", "web_search"),
)


def _short_path(path: str, width: int = 70) -> str:
    home = str(Path.home())
    short = "~" + path[len(home) :] if path == home or path.startswith((home + "/", home + "\\")) else path
    return short if len(short) <= width else "…" + short[1 - width :]


def _render_session(stats: SessionStats, top: int) -> Panel:
    ctx_pct = stats.context_pct
    ctx_color = "green" if ctx_pct < 40 else "yellow" if ctx_pct < 75 else "red"
    total = stats.total_cost
    breakdown = stats.cost_breakdown()

    def share(cost: float) -> str:
        return f"{cost / total * 100:.0f}%" if total else "0%"

    header = Table.grid(padding=(0, 2))
    header.add_column(style="dim", no_wrap=True)
    header.add_column()
    header.add_row(
        "Context",
        Text.from_markup(
            f"[{ctx_color}]{_context_bar(ctx_pct)}[/]  {_fmt_tokens(stats.current_context_tokens)} "
            f"/ {_fmt_window(stats.context_window)}  [{ctx_color}]{ctx_pct:.1f}%[/]"
        ),
    )
    header.add_row(
        "Cost",
        Text.from_markup(
            f"[bold {_tier_color(stats.cost_tier)}]{_fmt_cost(total)}[/]  ·  {_fmt_duration(stats.duration)}"
        ),
    )
    spent = sorted(((breakdown[k], name) for name, k in CATEGORIES if breakdown[k] >= total / 200 and total), reverse=True)
    if spent:
        header.add_row(
            "Where",
            Text.from_markup("  ·  ".join(f"{name} [cyan]{_fmt_cost(c)}[/] ({share(c)})" for c, name in spent)),
        )
    header.add_row(
        "Tokens",
        f"in {_fmt_tokens(stats.total_input_tokens)}  ·  "
        f"out {_fmt_tokens(stats.total_output_tokens)}  ·  "
        f"cache-read {_fmt_tokens(stats.total_cache_read_tokens)}  ·  "
        f"cache-write {_fmt_tokens(stats.total_cache_creation_tokens)}",
    )
    if stats.subagent_calls or stats.subagent_cost:
        sub_color = "yellow" if stats.subagent_cost > total / 2 else "default"
        n = stats.subagent_count or stats.subagent_calls
        header.add_row(
            "Subagents",
            Text.from_markup(
                f"[{sub_color}]{_plural(n, 'agent')}  ·  "
                f"{_fmt_cost(stats.subagent_cost)} ({share(stats.subagent_cost)} of the session)[/]"
            ),
        )
    if stats.model_breakdown:
        models = sorted(stats.model_breakdown.items(), key=lambda kv: -kv[1])
        header.add_row("Models", Text("  ·  ".join(f"{m} ×{n}" for m, n in models)))
    if stats.guessed_models:
        names = ", ".join(stats.guessed_models)
        header.add_row("Note", Text(f"no list price for {names}: priced like the latest of its family", style="yellow"))

    actions_table = Table(
        title="Recent actions (most recent first)",
        title_style="bold",
        title_justify="left",
        header_style="dim",
        box=box.SIMPLE_HEAD,
        pad_edge=False,
    )
    actions_table.add_column("time", style="dim", no_wrap=True)
    actions_table.add_column("action", overflow="ellipsis", no_wrap=True, min_width=24)
    actions_table.add_column("cost", justify="right", no_wrap=True)
    actions_table.add_column("out", justify="right", no_wrap=True)
    actions_table.add_column("ctx-read", justify="right", no_wrap=True)
    for a in stats.actions[:top]:
        actions_table.add_row(
            a.timestamp.astimezone().strftime("%H:%M:%S") if a.timestamp else "—",
            Text(a.label),
            _fmt_cost(a.cost),
            _fmt_tokens(a.output_tokens),
            _fmt_tokens(a.cache_read_tokens),
        )

    parts: list = [header]
    if top and stats.actions:
        parts += ["", actions_table]
    title = Text(f"claudestat v{__version__}")
    if stats.path:
        title.append(f" — {stats.path.stem[:8]}")
    if stats.cwd:
        title.append(f" @ {_short_path(stats.cwd, 48)}")
    return Panel(
        Group(*parts),
        title=title,
        title_align="left",
        subtitle="[dim]estimate at API list prices[/]",
        subtitle_align="right",
        border_style="cyan",
        padding=(1, 2, 0, 2),
    )


def _render_scan(report: ScanReport, top: int) -> Panel:
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="dim", no_wrap=True)
    summary.add_column()
    summary.add_row("Scope", f"{_plural(report.sessions_scanned, 'session')} in {_plural(report.projects_scanned, 'project')}")
    summary.add_row("Cost", f"{_fmt_cost(report.total_cost)}, subagents included")
    summary.add_row("File reads", f"{report.total_reads:,}, of which {report.redundant_count:,} repeated")
    waste_pct = report.total_waste / report.total_cost * 100 if report.total_cost else 0
    summary.add_row(
        "Repeated reads",
        Text.from_markup(f"at least [bold red]{_fmt_cost(report.total_waste)}[/]  ·  {waste_pct:.1f}% of the cost"),
    )

    parts: list = [summary]
    if report.redundant_reads and top:
        t = Table(
            title="Files read more than once (most expensive first)",
            title_style="bold",
            title_justify="left",
            header_style="dim",
            box=box.SIMPLE_HEAD,
            pad_edge=False,
        )
        t.add_column("reads", justify="right", no_wrap=True)
        t.add_column("sessions", justify="right", no_wrap=True)
        t.add_column("est. waste", justify="right", no_wrap=True)
        t.add_column("path", overflow="fold")
        for r in report.redundant_reads[:top]:
            t.add_row(str(r.count), str(len(r.sessions)), _fmt_cost(r.estimated_waste), Text(_short_path(r.path)))
        parts += ["", t]
    return Panel(
        Group(*parts),
        title=f"claudestat scan v{__version__}",
        title_align="left",
        subtitle="[dim]estimate at API list prices[/]",
        subtitle_align="right",
        border_style="magenta",
        padding=(1, 2, 0, 2),
    )


def _stats_to_dict(stats: SessionStats) -> dict:
    breakdown = stats.cost_breakdown()
    return {
        "session_file": str(stats.path) if stats.path else None,
        "tokens": {
            "input": stats.total_input_tokens,
            "output": stats.total_output_tokens,
            "cache_creation": stats.total_cache_creation_tokens,
            "cache_read": stats.total_cache_read_tokens,
        },
        "cost_usd": round(stats.total_cost, 4),
        "cost_breakdown": {k: round(v, 4) for k, v in breakdown.items()},
        "cost_tier": stats.cost_tier,
        "guessed_models": stats.guessed_models,
        "subagent_calls": stats.subagent_calls,
        "subagents": stats.subagent_count,
        "subagent_cost_usd": round(stats.subagent_cost, 4),
        "current_context_tokens": stats.current_context_tokens,
        "context_window": stats.context_window,
        "context_pct": round(stats.context_pct, 3),
        "duration_seconds": int(stats.duration.total_seconds()) if stats.duration else None,
        "models": stats.model_breakdown,
        "actions": [
            {
                "timestamp": a.timestamp.isoformat() if a.timestamp else None,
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


def _scan_to_dict(report: ScanReport) -> dict:
    return {
        "projects_scanned": report.projects_scanned,
        "sessions_scanned": report.sessions_scanned,
        "total_reads": report.total_reads,
        "total_cost_usd": round(report.total_cost, 4),
        "total_waste_usd": round(report.total_waste, 4),
        "redundant_count": report.redundant_count,
        "redundant_reads": [
            {
                "path": r.path,
                "count": r.count,
                "sessions": len(r.sessions),
                "estimated_waste_usd": round(r.estimated_waste, 4),
            }
            for r in report.redundant_reads
        ],
    }


def _find_session(project_dir: Path, session_id: str) -> Path:
    """Resolve a full or shortened session id: this project first, then every other one."""
    if not re.fullmatch(r"[\w-]+", session_id):
        raise click.ClickException(f"Not a session id: {session_id}")
    for folder, pattern in ((project_dir, f"{session_id}*.jsonl"), (projects_root(), f"*/{session_id}*.jsonl")):
        found = sorted(folder.glob(pattern)) if folder.is_dir() else []
        exact = [p for p in found if p.stem == session_id]
        if len(exact or found) == 1:
            return (exact or found)[0]
        if found:
            raise click.ClickException(f"{len(found)} sessions start with {session_id}: give more characters")
    raise click.ClickException(f"No session {session_id} in {projects_root()}")


@click.group(invoke_without_command=True)
@click.option("--cwd", type=click.Path(path_type=Path), default=None, help="Override project cwd (default: current)")
@click.option("--session", "session_id", default=None, help="Session UUID or its first characters, in any project")
@click.option("--top", type=click.IntRange(min=0), default=10, show_default=True, help="Number of recent actions to show")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of a rendered panel")
@click.version_option(__version__, prog_name="claudestat")
@click.pass_context
def main(ctx: click.Context, cwd: Path | None, session_id: str | None, top: int, as_json: bool) -> None:
    """Show context, tokens and cost of the current Claude Code session."""
    if ctx.invoked_subcommand is not None:
        return

    project_dir = project_dir_for_cwd(cwd)
    if session_id:
        session_path = _find_session(project_dir, session_id)
    else:
        session_path = find_active_session(project_dir)
        if session_path is None:
            raise click.ClickException(f"No session files found in {project_dir}")

    stats = compute_stats(session_path)

    if as_json:
        click.echo(json.dumps(_stats_to_dict(stats), indent=2))
        return

    Console().print(_render_session(stats, top=top))


@main.command()
@click.option("--projects-dir", type=click.Path(path_type=Path), default=None, help="Override ~/.claude/projects")
@click.option("--top", type=click.IntRange(min=0), default=20, show_default=True, help="Max entries to show")
@click.option("--min-repeats", type=click.IntRange(min=2), default=2, show_default=True, help="Only surface files read at least N times")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of a rendered panel")
def scan(projects_dir: Path | None, top: int, min_repeats: int, as_json: bool) -> None:
    """Scan every session and list the files that are read again and again."""
    report = scan_projects(projects_dir=projects_dir, min_repeats=min_repeats)
    if as_json:
        click.echo(json.dumps(_scan_to_dict(report), indent=2))
        return
    Console().print(_render_scan(report, top=top))


if __name__ == "__main__":
    main()
