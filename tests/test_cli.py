import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from claudestat.cli import main
from claudestat.session import project_slug

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def store(tmp_path: Path, monkeypatch) -> Path:
    """A fake Claude Code home with two projects; `tmp_path/app` is the current one."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("COLUMNS", "120")
    root = tmp_path / "config" / "projects"
    here, other = root / project_slug((tmp_path / "app").resolve()), root / "-other"
    for d in (here, other):
        d.mkdir(parents=True)
    shutil.copy(FIXTURES / "sample_session.jsonl", here / "aaaa1111-here.jsonl")
    shutil.copy(FIXTURES / "scan_session_b.jsonl", other / "bbbb2222-other.jsonl")
    shutil.copy(FIXTURES / "scan_session_b.jsonl", other / "bbbb3333-other.jsonl")
    return tmp_path


def run(store: Path, *args: str):
    return CliRunner().invoke(main, ["--cwd", str(store / "app"), *args])


def test_panel_shows_context_and_cost(store: Path):
    r = run(store)
    assert r.exit_code == 0, r.output
    for text in ("aaaa1111", "1.5k / 1M", "claude-opus-4-7 ×3", "Bash", "API list prices"):
        assert text in r.output


def test_json_output(store: Path):
    data = json.loads(run(store, "--json").output)
    assert data["context_window"] == 1_000_000
    assert data["guessed_models"] == []
    assert data["cost_usd"] == pytest.approx(sum(data["cost_breakdown"].values()), abs=1e-3)


def test_session_is_found_in_another_project_by_prefix(store: Path):
    r = run(store, "--session", "bbbb2")
    assert r.exit_code == 0
    assert "bbbb2222" in r.output


@pytest.mark.parametrize(
    ("session", "message"),
    [("bbbb", "2 sessions start with"), ("cccc", "No session cccc"), ("../../etc", "Not a session id")],
)
def test_session_errors_are_explained(store: Path, session: str, message: str):
    r = run(store, "--session", session)
    assert r.exit_code == 1
    assert message in r.output


def test_project_without_session(store: Path):
    r = CliRunner().invoke(main, ["--cwd", str(store / "empty")])
    assert r.exit_code == 1
    assert "No session files" in r.output


def test_scan_command(store: Path):
    r = CliRunner().invoke(main, ["scan"])
    assert r.exit_code == 0, r.output
    assert "/proj/shared.py" in r.output
