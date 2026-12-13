import csv
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_combined_report_includes_all_groups_and_pytest_outcomes(tmp_path):
    """Run an isolated pytest process so report hooks are tested end to end."""
    suite = tmp_path / "suite"
    suite.mkdir()
    artifact = tmp_path / "details" / "report.md"
    artifact.parent.mkdir()
    artifact.write_text("Detailed report")
    (suite / "test_parser.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('case', [(1, 'a'), (22, 'c'), (38, 'e')])\n"
        "def test_roundtrip(case): pass\n"
        "@pytest.mark.parametrize('case', [(12, 'image')])\n"
        "@pytest.mark.parametrize('force', [False, True])\n"
        "def test_docx_roundtrip_preserves_original(case, force):\n"
        "    assert not force, '<unsafe> & failure'\n",
    )
    with (suite / "test_parser.py").open("a") as stream:
        stream.write(
        "def test_case_30_skip(): pytest.skip('no headers')\n"
        "@pytest.fixture\n"
        "def broken(): raise RuntimeError('setup broken')\n"
        "def test_case_31_setup(broken): pass\n"
        f"ARTIFACT = {str(artifact)!r}\n"
        "def test_case_43_pass(request): request.node.qa['details_md'] = ARTIFACT\n"
        "@pytest.mark.xfail(reason='known')\n"
        "def test_case_44_xfail(): assert False\n"
        "@pytest.mark.xfail(reason='unexpected pass')\n"
        "def test_case_45_xpass(): pass\n"
        "@pytest.fixture\n"
        "def teardown_error():\n"
        "    yield\n"
        "    raise RuntimeError('teardown broken')\n"
        "def test_case_46_teardown(teardown_error): pass\n"
        )
    output = tmp_path / "results"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "tests.support.parser.pytest_plugin",
         "--parser-report-dir", str(output), str(suite)],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True, text=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    rows = json.loads((output / "results.json").read_text())
    assert len(rows) == 11
    assert {row["group"] for row in rows} == set("ABCDEF")
    assert {row["status"] for row in rows} == {"PASS", "FAIL", "SKIP", "XFAIL", "XPASS"}
    assert sum(row["level"] == "setup" for row in rows) == 1
    assert sum(row["level"] == "teardown" for row in rows) == 1
    with (output / "results.csv").open(encoding="utf-8-sig", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == len(rows)
    html = (output / "report.html").read_text()
    readme = (ROOT / "app" / "README.md").read_text(encoding="utf-8").splitlines()
    for group in "ABCDEF":
        heading = next(line.removeprefix("### ") for line in readme if line.startswith(f"### {group}. "))
        assert f"<h2>{heading}</h2>" in html
    assert "&lt;unsafe&gt;" in html
    assert '<a href="../details/report.md">Подробный отчёт</a>' in html
    filtered = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "tests.support.parser.pytest_plugin",
         "--parser-report-dir", str(output), "-m", "group_b or group_d", str(suite)],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True, text=True,
    )
    assert filtered.returncode == 1, filtered.stdout + filtered.stderr
    filtered_rows = json.loads((output / "results.json").read_text())
    assert len(filtered_rows) == 4
    assert {row["group"] for row in filtered_rows} == {"B", "D"}
