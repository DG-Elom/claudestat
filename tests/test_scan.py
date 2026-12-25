import shutil
from pathlib import Path

import pytest

from claudestat.scan import scan_projects


FIXTURES = Path(__file__).parent / "fixtures"


def _build_projects_dir(tmp_path: Path) -> Path:
    projects = tmp_path / "projects" / "test-proj"
    projects.mkdir(parents=True)
    shutil.copy(FIXTURES / "scan_session_a.jsonl", projects / "scan-a.jsonl")
    shutil.copy(FIXTURES / "scan_session_b.jsonl", projects / "scan-b.jsonl")
    return projects.parent


def test_scan_surfaces_files_read_in_multiple_sessions(tmp_path: Path):
    report = scan_projects(projects_dir=_build_projects_dir(tmp_path))
    assert report.sessions_scanned == 2
    assert report.total_reads == 4
    assert len(report.redundant_reads) == 1
    top = report.redundant_reads[0]
    assert top.path == "/proj/shared.py"
    assert top.count == 3
    assert len(top.sessions) == 2


def test_scan_estimates_waste_on_rereads_only(tmp_path: Path):
    report = scan_projects(projects_dir=_build_projects_dir(tmp_path))
    # Two extra reads of a 3,500-character file (about 1,000 tokens), written to the cache at $6.25 per million
    assert report.redundant_count == 2
    assert report.total_waste == pytest.approx(2 * 1_000 / 1_000_000 * 6.25)


def test_scan_respects_min_repeats(tmp_path: Path):
    report = scan_projects(projects_dir=_build_projects_dir(tmp_path), min_repeats=4)
    assert report.redundant_reads == []


def test_scan_handles_missing_dir(tmp_path: Path):
    report = scan_projects(projects_dir=tmp_path / "nope")
    assert report.sessions_scanned == 0
    assert report.redundant_reads == []


def test_forked_session_is_not_billed_twice(tmp_path: Path):
    root = _build_projects_dir(tmp_path)
    before = scan_projects(projects_dir=root)
    shutil.copy(root / "test-proj" / "scan-b.jsonl", root / "test-proj" / "fork-of-b.jsonl")
    after = scan_projects(projects_dir=root)
    assert after.total_cost == pytest.approx(before.total_cost)
    assert after.total_reads == before.total_reads
    assert after.sessions_scanned == 3


def test_subagents_count_in_the_cost_but_not_as_sessions(tmp_path: Path):
    root = _build_projects_dir(tmp_path)
    before = scan_projects(projects_dir=root)
    sub = root / "test-proj" / "scan-b" / "subagents" / "agent-1.jsonl"
    sub.parent.mkdir(parents=True)
    text = (FIXTURES / "scan_session_a.jsonl").read_text().replace('"a1"', '"c1"').replace('"a2"', '"c2"')
    sub.write_text(text)
    after = scan_projects(projects_dir=root)
    assert (after.sessions_scanned, after.projects_scanned) == (2, 1)
    assert after.total_cost > before.total_cost
    assert after.redundant_reads[0].sessions == {"scan-a", "scan-b"}
