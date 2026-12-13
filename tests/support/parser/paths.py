from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES_ROOT = ROOT / "tests" / "fixtures" / "parsing"


def report_directory(config):
    directory = Path(config.getoption("--parser-report-dir"))
    return directory if directory.is_absolute() else Path(config.rootpath) / directory
