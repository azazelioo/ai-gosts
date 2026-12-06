from __future__ import annotations

import functools
import importlib.util
import json
import shutil
import traceback
from pathlib import Path
from typing import Any, Callable, TypeVar

import pytest
from docx import Document

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
BLOCK_F_RESULTS = REPOSITORY_ROOT / "test-results" / "parsing" / "block_f"

_TEST_DESCRIPTIONS = {
    "test_case_46_parse_is_deterministic": (
        "Проверяет, что повторный разбор одного DOCX даёт одинаковый Markdown."
    ),
    "test_case_47_save_then_load_preserves_markdown": (
        "Проверяет сохранение Docling-документа и сохранение Markdown после повторной загрузки."
    ),
    "test_case_48_load_works_after_moving_markup_and_assets": (
        "Проверяет повторную загрузку Markdown после перемещения файла и папки assets, "
        "а также доступность изображений."
    ),
    "test_case_49_two_saves_do_not_overwrite_each_other": (
        "Проверяет, что два последовательных сохранения одного документа создают "
        "разные Markdown-файлы и отдельные папки assets."
    ),
    "test_case_50_save_load_document_without_images_or_tables": (
        "Проверяет сохранение и загрузку документа без изображений и таблиц "
        "с сохранением Markdown."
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

    def step(self, name: str, action: Callable[[], Any]) -> Any:
        try:
            result = action()
        except Exception as exc:
            self._add(
                name,
                False,
                {"exception": type(exc).__name__, "message": str(exc)},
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


def _require_docling() -> None:
    if (
        importlib.util.find_spec("docling") is None
        or importlib.util.find_spec("docling_core") is None
    ):
        pytest.skip(
            "Для тестов 46–50 требуется окружение app с установленным Docling (uv sync)."
        )


def _make_docx(path: Path, *, with_image: bool = False) -> None:
    document = Document()
    document.add_heading("Тестовый документ для Docling", level=1)
    document.add_paragraph("Один обычный абзац для проверки конвейера.")
    if with_image:
        from PIL import Image

        image_path = path.with_suffix(".png")
        Image.new("RGB", (40, 30), (30, 120, 200)).save(image_path)
        document.add_paragraph("Изображение ниже:")
        document.add_picture(str(image_path))
    document.save(path)


def _api():
    # Импортируем лениво, чтобы редакторские тесты не требовали Docling.
    from app.parsing import load, parse, save

    return parse, save, load


@_reported
def test_case_46_parse_is_deterministic(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    _require_docling()

    source = case_output_dir / "case_46.docx"
    report.step("Создание исходного DOCX", lambda: _make_docx(source))
    parse, _, _ = _api()

    first = report.step("Первый разбор DOCX", lambda: parse(source))
    second = report.step("Повторный разбор DOCX", lambda: parse(source))

    first_md = report.step("Экспорт Markdown после первого разбора", first.export_to_markdown)
    second_md = report.step("Экспорт Markdown после второго разбора", second.export_to_markdown)
    report.check(
        "Результаты двух разборов идентичны",
        first_md == second_md,
        {
            "first_markdown_length": len(first_md),
            "second_markdown_length": len(second_md),
        },
    )


@_reported
def test_case_47_save_then_load_preserves_markdown(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    _require_docling()

    source = case_output_dir / "case_47.docx"
    report.step("Создание исходного DOCX", lambda: _make_docx(source))
    parse, save, load = _api()

    document = report.step("Разбор исходного DOCX", lambda: parse(source))
    before = report.step("Экспорт исходного Markdown", document.export_to_markdown)
    markup_path = report.step(
        "Сохранение документа",
        lambda: save(document, source, case_output_dir / "out"),
    )
    report.check("Markdown-файл создан", markup_path.is_file(), {"path": str(markup_path)})

    restored = report.step(
        "Повторная загрузка сохранённого документа",
        lambda: load(markup_path),
    )
    after = report.step("Экспорт Markdown после загрузки", restored.export_to_markdown)
    report.check(
        "Markdown не изменился после save/load",
        after == before,
        {
            "original_markdown_length": len(before),
            "restored_markdown_length": len(after),
        },
    )


@_reported
def test_case_48_load_works_after_moving_markup_and_assets(
    case_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    _require_docling()

    source = case_output_dir / "case_48.docx"
    report.step(
        "Создание исходного DOCX с изображением",
        lambda: _make_docx(source, with_image=True),
    )

    from docling_core.utils.settings import settings

    monkeypatch.setattr(settings, "allow_image_file_uri", True)
    parse, save, load = _api()

    document = report.step("Разбор DOCX с изображением", lambda: parse(source))
    markup_path = report.step(
        "Сохранение документа с изображением",
        lambda: save(document, source, case_output_dir / "out"),
    )
    assets_dir = markup_path.with_name(f"{markup_path.stem}_assets")

    report.check(
        "Markdown-файл и папка assets созданы",
        markup_path.is_file() and assets_dir.is_dir(),
        {
            "markdown_exists": markup_path.is_file(),
            "assets_exists": assets_dir.is_dir(),
        },
    )

    moved_dir = case_output_dir / "moved"
    report.step("Создание папки для перемещённых файлов", moved_dir.mkdir)
    moved_markup = moved_dir / markup_path.name
    moved_assets = moved_dir / assets_dir.name

    def move_files() -> None:
        shutil.move(str(markup_path), moved_markup)
        shutil.move(str(assets_dir), moved_assets)

    report.step("Перемещение Markdown и папки assets", move_files)
    report.check(
        "Markdown и assets находятся в новой папке",
        moved_markup.is_file() and moved_assets.is_dir(),
        {
            "markdown_exists": moved_markup.is_file(),
            "assets_exists": moved_assets.is_dir(),
        },
    )

    restored = report.step(
        "Загрузка документа из новой папки",
        lambda: load(moved_markup),
    )
    pictures_with_images = [
        item for item in restored.pictures if item.image is not None
    ]
    report.check(
        "После загрузки найдены изображения",
        bool(pictures_with_images),
        {"pictures_with_images": len(pictures_with_images)},
    )

    for index, picture in enumerate(pictures_with_images, start=1):
        image = report.step(
            f"Получение изображения №{index}",
            lambda picture=picture: picture.get_image(restored),
        )
        report.check(
            f"Изображение №{index} доступно после перемещения",
            image is not None,
        )


@_reported
def test_case_49_two_saves_do_not_overwrite_each_other(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    _require_docling()

    source = case_output_dir / "case_49.docx"
    report.step("Создание исходного DOCX", lambda: _make_docx(source))
    parse, save, _ = _api()

    document = report.step("Разбор исходного DOCX", lambda: parse(source))
    output_dir = case_output_dir / "out"

    first = report.step(
        "Первое сохранение документа",
        lambda: save(document, source, output_dir),
    )
    report.check(
        "Результат первого сохранения существует",
        first.is_file(),
        {"first_file": str(first)},
    )

    first_assets = first.with_name(f"{first.stem}_assets")
    report.check(
        "Папка assets первого сохранения существует",
        first_assets.is_dir(),
        {"first_assets": str(first_assets)},
    )

    second = report.step(
        "Второе сохранение того же документа",
        lambda: save(document, source, output_dir),
    )
    report.check(
        "Два сохранения создали разные Markdown-файлы",
        first != second,
        {"first_file": str(first), "second_file": str(second)},
    )
    report.check("Второй Markdown-файл существует", second.is_file())

    second_assets = second.with_name(f"{second.stem}_assets")
    report.check(
        "Папка assets второго сохранения существует",
        second_assets.is_dir(),
        {"second_assets": str(second_assets)},
    )


@_reported
def test_case_50_save_load_document_without_images_or_tables(
    case_output_dir: Path,
    block_f_report: _TestReport,
) -> None:
    report = block_f_report
    _require_docling()

    source = case_output_dir / "case_50.docx"
    report.step(
        "Создание исходного DOCX без изображений",
        lambda: _make_docx(source, with_image=False),
    )
    parse, save, load = _api()

    document = report.step("Разбор исходного DOCX", lambda: parse(source))
    report.check(
        "В документе отсутствуют изображения",
        len(document.pictures) == 0,
        {"pictures": len(document.pictures)},
    )
    report.check(
        "В документе отсутствуют таблицы",
        len(document.tables) == 0,
        {"tables": len(document.tables)},
    )

    original_md = report.step("Экспорт исходного Markdown", document.export_to_markdown)
    markup_path = report.step(
        "Сохранение документа",
        lambda: save(document, source, case_output_dir / "out"),
    )
    report.check("Markdown-файл создан", markup_path.is_file(), {"path": str(markup_path)})

    restored = report.step(
        "Повторная загрузка документа",
        lambda: load(markup_path),
    )
    restored_md = report.step("Экспорт Markdown после загрузки", restored.export_to_markdown)
    report.check(
        "Markdown сохранился после save/load",
        restored_md == original_md,
        {
            "original_markdown_length": len(original_md),
            "restored_markdown_length": len(restored_md),
        },
    )
