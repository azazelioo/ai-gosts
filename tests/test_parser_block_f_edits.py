from __future__ import annotations

import functools
import json
import shutil
import traceback
from pathlib import Path
from typing import Any, Callable, TypeVar

import pytest
from docx import Document

from app.parsing import apply_edits, extract

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
BLOCK_F_RESULTS = REPOSITORY_ROOT / "test-results" / "parsing" / "block_f"

_TEST_DESCRIPTIONS = {
    "test_case_43_empty_unknown_partial_and_empty_string_edits": (
        "Проверяет пустые, неизвестные и частичные edits, а также удаление текста "
        "пустой строкой без удаления самого абзаца."
    ),
    "test_case_44_tabs_and_newlines_are_written_literally": (
        "Проверяет сохранение табуляции и переводов строк при записи текста в DOCX."
    ),
    "test_case_45_changed_source_can_shift_paragraph_ids": (
        "Проверяет поведение старого ID абзаца после вставки нового абзаца "
        "в начало исходного DOCX."
    ),
}

_F = TypeVar("_F", bound=Callable[..., Any])


class _TestReport:
    """Собирает проверки теста и сохраняет report.md в папке теста."""

    def __init__(self, test_name: str, case_dir: Path) -> None:
        self.test_name = test_name
        self.case_dir = case_dir
        self.checks: list[dict[str, Any]] = []

    def _add(
        self,
        name: str,
        passed: bool,
        metrics: dict[str, Any] | None = None,
    ) -> None:
        self.checks.append({
            "name": name,
            "passed": passed,
            "metrics": metrics or {},
        })

    def step(
        self,
        name: str,
        action: Callable[[], Any],
    ) -> Any:
        """Выполняет действие и записывает OK либо исключение как FAILED."""
        try:
            result = action()
        except Exception as exc:
            self._add(
                name,
                False,
                {
                    "exception": type(exc).__name__,
                    "message": str(exc),
                },
            )
            raise

        self._add(name, True)
        return result

    def check(
        self,
        name: str,
        condition: Any,
        metrics: dict[str, Any] | None = None,
    ) -> None:
        """Записывает результат условия; при FAILED завершает тест ошибкой."""
        passed = bool(condition)
        self._add(name, passed, metrics)
        assert passed, f"Проверка не пройдена: {name}"

    def write(self, status: str, error: str | None = None) -> None:
        description = _TEST_DESCRIPTIONS.get(
            self.test_name,
            "Описание теста не задано.",
        )
        lines = [
            "# Отчёт проверки DOCX — группа F",
            "",
            f"- Тест: `{self.test_name}`",
            f"- Проверялось: {description}",
            f"- Итог: **{status}**",
            "- Статус отражает фактический результат выполнения теста pytest.",
            "",
            "## Результаты проверок",
            "",
            "| Уровень | Проверка | Статус |",
            "|---|---|---|",
        ]

        if self.checks:
            for index, item in enumerate(self.checks, start=1):
                check_status = "OK" if item["passed"] else "FAILED"
                lines.append(f"| {index} | {item['name']} | **{check_status}** |")
                if item["metrics"]:
                    metrics = json.dumps(
                        item["metrics"],
                        ensure_ascii=False,
                        sort_keys=True,
                        default=str,
                    )
                    lines.extend(["", f"Метрики: `{metrics}`"])
        else:
            lines.append("| — | Проверки не были выполнены | — |")

        if error:
            lines.extend([
                "",
                "## Ошибка / причина пропуска",
                "",
                "```text",
                error.rstrip(),
                "```",
            ])

        artifacts = sorted(
            path for path in self.case_dir.rglob("*")
            if path.is_file() and path.name != "report.md"
        )
        lines.extend(["", "## Созданные файлы", ""])
        if artifacts:
            lines.extend(
                f"- `{path.relative_to(self.case_dir).as_posix()}`"
                for path in artifacts
            )
        else:
            lines.append("Файлы не созданы.")

        self.case_dir.mkdir(parents=True, exist_ok=True)
        (self.case_dir / "report.md").write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8",
        )


def _reported(test_func: _F) -> _F:
    """Сохраняет отчёт и при успехе, и при падении, и при pytest.skip."""

    @functools.wraps(test_func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        report: _TestReport = kwargs["block_f_report"]
        status = "PASSED"
        error: str | None = None

        try:
            return test_func(*args, **kwargs)
        except pytest.skip.Exception as exc:
            status = "SKIPPED"
            error = str(exc)
            raise
        except Exception as exc:
            status = "FAILED"
            error = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )
            raise
        finally:
            report.write(status, error)

    return wrapper  # type: ignore[return-value]


@pytest.fixture
def case_output_dir(request: pytest.FixtureRequest) -> Path:
    case_dir = BLOCK_F_RESULTS / request.node.name

    if case_dir.exists():
        shutil.rmtree(case_dir)

    case_dir.mkdir(parents=True, exist_ok=True)
    return case_dir


@pytest.fixture
def block_f_report(
    request: pytest.FixtureRequest,
    case_output_dir: Path,
) -> _TestReport:
    return _TestReport(request.node.name, case_output_dir)


def _make_three_paragraph_docx(path: Path) -> None:
    document = Document()
    document.add_paragraph("Первый абзац")
    document.add_paragraph("Второй абзац")
    document.add_paragraph("Третий абзац")
    document.save(path)


@_reported
def test_case_43_empty_unknown_partial_and_empty_string_edits(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    source = case_output_dir / "case_43.docx"
    report.step("Создание исходного DOCX", lambda: _make_three_paragraph_docx(source))
    original_texts = report.step(
        "Чтение исходных абзацев",
        lambda: [paragraph.text for paragraph in Document(source).paragraphs],
    )

    empty_output = case_output_dir / "empty_edits.docx"
    report.step(
        "Применение пустого набора edits",
        lambda: apply_edits(source, empty_output, {}),
    )
    empty_texts = [p.text for p in Document(empty_output).paragraphs]
    report.check(
        "Пустой edits не изменяет документ",
        empty_texts == original_texts,
        {"paragraphs": len(empty_texts)},
    )

    unknown_output = case_output_dir / "unknown_id.docx"
    report.step(
        "Применение неизвестного ID",
        lambda: apply_edits(
            source,
            unknown_output,
            {"body/p999": "Такого абзаца нет"},
        ),
    )
    unknown_texts = [p.text for p in Document(unknown_output).paragraphs]
    report.check(
        "Неизвестный ID игнорируется",
        unknown_texts == original_texts,
        {"paragraphs": len(unknown_texts)},
    )

    partial_output = case_output_dir / "partial_edits.docx"
    report.step(
        "Применение частичной правки",
        lambda: apply_edits(
            source,
            partial_output,
            {"body/p0": "Изменён только первый"},
        ),
    )
    partial_texts = [p.text for p in Document(partial_output).paragraphs]
    expected_partial = [
        "Изменён только первый",
        "Второй абзац",
        "Третий абзац",
    ]
    report.check(
        "Изменён только указанный абзац, остальные сохранены",
        partial_texts == expected_partial,
        {"actual_paragraphs": partial_texts},
    )

    blank_output = case_output_dir / "empty_string.docx"
    report.step(
        "Применение пустой строки",
        lambda: apply_edits(source, blank_output, {"body/p0": ""}),
    )
    blank_doc = Document(blank_output)
    report.check(
        "Пустая строка удаляет текст, но не сам абзац",
        len(blank_doc.paragraphs) == 3 and blank_doc.paragraphs[0].text == "",
        {
            "paragraphs": len(blank_doc.paragraphs),
            "first_paragraph": blank_doc.paragraphs[0].text,
        },
    )
    report.check(
        "Следующий абзац остаётся без изменений",
        blank_doc.paragraphs[1].text == "Второй абзац",
        {"second_paragraph": blank_doc.paragraphs[1].text},
    )


@_reported
def test_case_44_tabs_and_newlines_are_written_literally(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    source = case_output_dir / "case_44.docx"
    output = case_output_dir / "case_44_result.docx"
    report.step("Создание исходного DOCX", lambda: _make_three_paragraph_docx(source))

    replacement = "Первая строка\nВторая строка\tТретий фрагмент"
    report.step(
        "Запись текста с табуляцией и переводом строки",
        lambda: apply_edits(source, output, {"body/p0": replacement}),
    )
    actual = report.step(
        "Чтение изменённого абзаца",
        lambda: Document(output).paragraphs[0].text,
    )
    report.check(
        "Текст после сохранения совпадает с исходной строкой",
        actual == replacement,
        {"expected": replacement, "actual": actual},
    )


@_reported
def test_case_45_changed_source_can_shift_paragraph_ids(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    source = case_output_dir / "case_45.docx"
    modified_source = case_output_dir / "case_45_modified.docx"
    output = case_output_dir / "case_45_result.docx"

    report.step("Создание исходного DOCX", lambda: _make_three_paragraph_docx(source))
    old_texts = report.step("Извлечение исходных ID", lambda: extract(source))
    report.check(
        "В исходном документе найден body/p0",
        "body/p0" in old_texts,
        {"body/p0_present": "body/p0" in old_texts},
    )

    def insert_paragraph() -> None:
        changed = Document(source)
        changed.paragraphs[0].insert_paragraph_before("Новый абзац в начале")
        changed.save(modified_source)

    report.step("Вставка нового абзаца в начало документа", insert_paragraph)

    report.step(
        "Применение правки по старому ID body/p0",
        lambda: apply_edits(
            modified_source,
            output,
            {"body/p0": "Правка, рассчитанная для старого первого абзаца"},
        ),
    )

    result = report.step("Чтение результата DOCX", lambda: Document(output))
    actual_texts = [paragraph.text for paragraph in result.paragraphs]
    report.check(
        "Старая правка применена к первому абзацу изменённого документа",
        actual_texts[0] == "Правка, рассчитанная для старого первого абзаца",
        {"actual_first_paragraph": actual_texts[0]},
    )
    report.check(
        "Исходные абзацы после первого сохранены",
        actual_texts[1:] == ["Первый абзац", "Второй абзац", "Третий абзац"],
        {"paragraphs_after_first": actual_texts[1:]},
    )
