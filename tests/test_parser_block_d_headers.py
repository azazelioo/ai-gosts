from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document

from app.parsing import extract


FIXTURES = Path(__file__).parent / "fixtures" / "parsing" / "block_d"
CASE_30_FILES = sorted(FIXTURES.rglob("case_30*.docx"))


@pytest.mark.parametrize(
    "case",
    CASE_30_FILES or [None],
    ids=[path.name for path in CASE_30_FILES] or ["case-30-пока-не-добавлен"],
)
def test_case_30_first_and_even_page_headers_are_not_extracted(case: Path | None) -> None:
    if case is None:
        pytest.skip("Добавь DOCX для сценария 30 в tests/fixtures/parsing/block_d/.")

    document = Document(case)
    special_header_texts: list[str] = []
    for section in document.sections:
        for kind in ("header", "footer"):
            if section.different_first_page_header_footer:
                first_page_part = getattr(section, f"first_page_{kind}")
                special_header_texts.extend(
                    paragraph.text.strip()
                    for paragraph in first_page_part.paragraphs
                    if paragraph.text.strip()
                )
            if document.settings.odd_and_even_pages_header_footer:
                even_page_part = getattr(section, f"even_page_{kind}")
                special_header_texts.extend(
                    paragraph.text.strip()
                    for paragraph in even_page_part.paragraphs
                    if paragraph.text.strip()
                )

    if not special_header_texts:
        pytest.skip("В DOCX нет заполненных отдельных колонтитулов первой/чётных страниц.")

    extracted_values = set(extract(case).values())
    unexpectedly_extracted = [text for text in special_header_texts if text in extracted_values]
    assert not unexpectedly_extracted, (
        "README описывает ограничение: extract() не обходит колонтитулы первой и чётных страниц. "
        f"Однако следующие значения попали в результат: {unexpectedly_extracted}"
    )
