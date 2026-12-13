from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.parsing import apply_edits, extract
from tests.parser_support.docx_comparator import compare_docx


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_ROOT = Path(__file__).parent / "fixtures" / "parsing"
REPORTS_ROOT = Path(os.getenv("PARSER_TEST_REPORTS", REPOSITORY_ROOT / "test-results" / "parsing"))
RENDER_COMPARISON = os.getenv("PARSER_COMPARE_RENDER", "0").lower() in {"1", "true", "yes"}


def _discover_docx_cases() -> list[Path]:
    return sorted(
        path
        for block in ("block_b", "block_d", "block_f")
        for path in (FIXTURES_ROOT / block).rglob("*.docx")
    )


DOCX_CASES = _discover_docx_cases()


@pytest.mark.parametrize(
    "case",
    DOCX_CASES or [None],
    ids=[case.relative_to(FIXTURES_ROOT).as_posix() for case in DOCX_CASES] or ["DOCX-файлы-пока-не-добавлены"],
)
@pytest.mark.parametrize("force", [False, True], ids=["without-force", "with-force"])
def test_docx_roundtrip_preserves_original(case: Path | None, force: bool) -> None:
    """Run every added B/D/F DOCX through extract -> apply_edits -> comparator."""
    if case is None:
        pytest.skip(
            "Пока нет DOCX. Добавь файлы в tests/fixtures/parsing/block_b, block_d или block_f."
        )


    relative_case = case.relative_to(FIXTURES_ROOT).with_suffix("").as_posix()
    mode = "force" if force else "no_force"

    report_dir = REPORTS_ROOT / relative_case / mode

    docx_output_dir = report_dir / "docx"
    docx_output_dir.mkdir(parents=True, exist_ok=True)

    output = docx_output_dir / f"{case.stem}_{mode}.docx"

    # Запускаем парсер
    extracted_texts = extract(case)
    apply_edits(case, output, extracted_texts, force=force)

    report = compare_docx(
        case,
        output,
        render=RENDER_COMPARISON,
        report_dir=report_dir,
    )
    report.write(report_dir / "report.json", report_dir / "report.md")

    assert report.ok, (
        f"Документ {relative_case} изменился в режиме {mode}.\n"
        f"{report.to_markdown()}\n"
        f"Полный отчёт: {report_dir / 'report.md'}"
    )
