import shutil
from pathlib import Path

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
    # Waste charges the re-read turns, not the initial read
    assert report.redundant_count == 2
    assert report.total_waste > 0


def test_scan_respects_min_repeats(tmp_path: Path):
    report = scan_projects(projects_dir=_build_projects_dir(tmp_path), min_repeats=4)
    assert report.redundant_reads == []


def test_scan_handles_missing_dir(tmp_path: Path):
    report = scan_projects(projects_dir=tmp_path / "nope")
    assert report.sessions_scanned == 0
    assert report.redundant_reads == []
