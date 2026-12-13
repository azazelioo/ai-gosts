"""Detailed step-by-step reports shared by parser editing and Docling tests."""

import functools
import json
from pathlib import Path
import re
import traceback
from typing import Any, Callable, TypeVar

import pytest

from tests.qa_ace.catalog import TITLES

_F = TypeVar("_F", bound=Callable[..., Any])


class CaseReport:
    def __init__(self, test_name: str, case_dir: Path) -> None:
        self.test_name = test_name
        self.case_dir = case_dir
        self.checks: list[dict[str, Any]] = []

    def _add(self, name: str, passed: bool, metrics: dict[str, Any] | None = None) -> None:
        self.checks.append({"name": name, "passed": passed, "metrics": metrics or {}})

    def step(self, name: str, action: Callable[[], Any]) -> Any:
        try:
            result = action()
        except Exception as exc:
            self._add(name, False, {"exception": type(exc).__name__, "message": str(exc)})
            raise
        self._add(name, True)
        return result

    def check(self, name: str, condition: Any, metrics: dict[str, Any] | None = None) -> None:
        passed = bool(condition)
        self._add(name, passed, metrics)
        assert passed, f"Проверка не пройдена: {name}"

    def write(self, status: str, error: str | None = None) -> None:
        number = int(re.match(r"test_case_(\d+)_", self.test_name)[1])
        lines = [
            "# Отчёт проверки DOCX — группа F",
            "",
            f"- Тест: `{self.test_name}`",
            f"- Проверялось: {TITLES[number - 1]}",
            f"- Итог: **{status}**",
            "- Статус отражает фактический результат выполнения теста pytest.",
            "",
            "## Результаты проверок",
            "",
            "| Уровень | Проверка | Статус |",
            "|---|---|---|",
        ]
        for index, item in enumerate(self.checks, start=1):
            check_status = "OK" if item["passed"] else "FAILED"
            lines.append(f"| {index} | {item['name']} | **{check_status}** |")
            if item["metrics"]:
                metrics = json.dumps(item["metrics"], ensure_ascii=False, sort_keys=True, default=str)
                lines.extend(["", f"Метрики: `{metrics}`"])
        if not self.checks:
            lines.append("| — | Проверки не были выполнены | — |")
        if error:
            lines.extend(["", "## Ошибка / причина пропуска", "", "```text", error.rstrip(), "```"])
        artifacts = sorted(
            path for path in self.case_dir.rglob("*")
            if path.is_file() and path.name != "report.md"
        )
        lines.extend(["", "## Созданные файлы", ""])
        if artifacts:
            lines.extend(f"- `{path.relative_to(self.case_dir).as_posix()}`" for path in artifacts)
        else:
            lines.append("Файлы не созданы.")
        self.case_dir.mkdir(parents=True, exist_ok=True)
        (self.case_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def reported(test_func: _F) -> _F:
    """Write diagnostics even when a test fails or is skipped."""
    @functools.wraps(test_func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        report: CaseReport = kwargs["case_report"]
        status = "PASSED"
        error = None
        try:
            return test_func(*args, **kwargs)
        except pytest.skip.Exception as exc:
            status = "SKIPPED"
            error = str(exc)
            raise
        except Exception as exc:
            status = "FAILED"
            error = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            raise
        finally:
            report.write(status, error)

    return wrapper  # type: ignore[return-value]
