"""Shared pytest reporting for parser scenarios A–F."""

import csv
import json
import os
from pathlib import Path
import re
import time

import pytest

from tests.qa_ace.catalog import TITLES
from tests.qa_ace.reporting import render

GROUPS = (
    ("A", range(1, 12)), ("B", range(12, 22)), ("C", range(22, 29)),
    ("D", range(29, 38)), ("E", range(38, 43)), ("F", range(43, 51)),
)


def scenario(item):
    """Return a scenario number/variant without collecting unrelated tests."""
    params = getattr(getattr(item, "callspec", None), "params", {})
    case = params.get("case")
    filename = Path(item.path).name
    if filename != "test_parser.py":
        return None
    if isinstance(case, tuple) and len(case) == 2:
        return case
    if isinstance(case, Path):
        match = re.match(r"case_(\d+)", case.stem)
        if match:
            return int(match[1]), case.stem
    match = re.match(r"test_case_(\d+)_", item.originalname or item.name)
    if match:
        return int(match[1]), ""
    # The roundtrip module may have no source documents at collection time.
    return None


def pytest_addoption(parser):
    parser.addoption(
        "--parser-report-dir", default="test-results",
        help="Каталог единого HTML/CSV/JSON-отчёта по тестам парсера A–F",
    )


def pytest_configure(config):
    config._parser_report_rows = []
    for group, _ in GROUPS:
        config.addinivalue_line("markers", f"group_{group.lower()}: сценарии группы {group}")


def pytest_collection_modifyitems(items):
    for item in items:
        selected = scenario(item)
        if selected is not None:
            group = next((name for name, numbers in GROUPS if selected[0] in numbers), None)
            if group is not None:
                item.add_marker(f"group_{group.lower()}")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    item.qa = {}
    item._parser_started = time.perf_counter()
    item._parser_phases = []
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    item._parser_phases.append(report)
    if report.when != "teardown":
        return
    selected = scenario(item)
    if selected is None:
        return
    number, variant = selected
    group = next((name for name, numbers in GROUPS if number in numbers), None)
    if group is None:
        return
    # Report one row per test; setup/teardown failures override a passing call.
    phases = item._parser_phases
    decisive = next((phase for phase in phases if phase.failed), None)
    if decisive is None:
        decisive = next((phase for phase in phases if phase.skipped), None)
    if decisive is None:
        decisive = next((phase for phase in phases if phase.when == "call"), report)
    status = {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP"}[decisive.outcome]
    if hasattr(decisive, "wasxfail"):
        status = "XFAIL" if decisive.skipped else "XPASS"
    reason = str(decisive.longrepr) if decisive.longrepr else ""
    params = getattr(getattr(item, "callspec", None), "params", {})
    fn = item.originalname or item.name
    row = {
        "nodeid": item.nodeid,
        "case": number, "group": group, "title": TITLES[number - 1],
        "variant": variant, "scenario": fn,
        "mode": ("force" if params["force"] else "normal") if "force" in params else "—",
        "expected": (item.function.__doc__ or TITLES[number - 1]).strip(),
        "actual": reason or "Проверка завершилась успешно",
        "status": status, "level": decisive.when, "metric": "",
        "defect": reason if status in {"FAIL", "XFAIL"} else "",
        "hypothesis": (
            {"XFAIL": "подтвердилась", "XPASS": "не подтвердилась"}.get(status, "")
            if fn == "test_known" else ""
        ),
        "rss_peak_mib": "", "screenshot": "",
    }
    row.update(item.qa)
    detail_report = item.funcargs.get("case_report")
    if detail_report is not None:
        row["metric"] = json.dumps(detail_report.checks, ensure_ascii=False, default=str)
        row["details_md"] = str(detail_report.case_dir / "report.md")
    row["seconds"] = round(time.perf_counter() - item._parser_started, 4)
    # Canonical pytest results must not be overwritten by diagnostic fixtures.
    row["status"] = status
    row["actual"] = reason or "Проверка завершилась успешно"
    for key in ("details", "details_md", "screenshot"):
        if row.get(key):
            artifact = Path(row[key])
            if not artifact.is_absolute():
                # Existing A/C/E diagnostics use paths relative to their directory.
                from tests.qa_ace.catalog import REPORT

                artifact = REPORT / artifact
            row[key] = os.path.relpath(artifact, report_directory(item.config))
    item.config._parser_report_rows.append(row)


def report_directory(config):
    directory = Path(config.getoption("--parser-report-dir"))
    return directory if directory.is_absolute() else Path(config.rootpath) / directory


def pytest_sessionfinish(session, exitstatus):
    rows = session.config._parser_report_rows
    if not rows:
        return
    directory = report_directory(session.config)
    directory.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with (directory / "results.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, keys)
        writer.writeheader()
        writer.writerows(rows)
    (directory / "results.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    (directory / "report.html").write_text(render(rows), encoding="utf-8")


def pytest_terminal_summary(terminalreporter):
    if terminalreporter.config._parser_report_rows:
        terminalreporter.write_sep(
            "-", f"Отчёт A–F: {report_directory(terminalreporter.config) / 'report.html'}",
        )
