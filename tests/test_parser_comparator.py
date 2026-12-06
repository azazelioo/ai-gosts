from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from docx import Document

from app.parsing import apply_edits, extract
from tests.parser_support.docx_comparator import compare_docx


def test_identical_docx_has_no_differences(tmp_path: Path) -> None:
    original = tmp_path / "original.docx"
    result = tmp_path / "copy.docx"

    document = Document()
    document.add_heading("Проверка", level=1)
    document.add_paragraph("Обычный текст документа")
    document.save(original)
    shutil.copy2(original, result)

    report = compare_docx(original, result)

    assert report.ok, report.to_markdown()
    assert report.has_differences is False


def test_comparator_detects_changed_document_text(tmp_path: Path) -> None:
    original = tmp_path / "original.docx"
    result = tmp_path / "result.docx"

    document = Document()
    document.add_paragraph("Исходный текст")
    document.save(original)

    changed = Document(original)
    changed.paragraphs[0].text = "Изменённый текст"
    changed.save(result)

    report = compare_docx(original, result)

    assert report.has_differences is True
    xml_check = next(check for check in report.checks if check.level == "xml")
    assert xml_check.passed is False
    assert any("word/document.xml" in item for item in xml_check.details)


def test_comparator_writes_json_and_markdown_reports(tmp_path: Path) -> None:
    original = tmp_path / "original.docx"
    result = tmp_path / "result.docx"
    Document().save(original)
    shutil.copy2(original, result)

    report = compare_docx(original, result)
    json_path = tmp_path / "report.json"
    markdown_path = tmp_path / "report.md"
    report.write(json_path, markdown_path)

    assert json_path.is_file()
    assert markdown_path.is_file()
    assert '"ok": true' in json_path.read_text(encoding="utf-8")
    assert "Отчёт сравнения DOCX" in markdown_path.read_text(encoding="utf-8")


def test_comparator_detects_changed_image_asset(tmp_path: Path) -> None:
    from PIL import Image

    original = tmp_path / "original_with_image.docx"
    result = tmp_path / "result_with_image.docx"
    image_path = tmp_path / "sample.png"
    Image.new("RGB", (20, 20), (20, 80, 160)).save(image_path)

    document = Document()
    document.add_paragraph("Картинка")
    document.add_picture(str(image_path))
    document.save(original)

    with zipfile.ZipFile(original, "r") as source_zip, zipfile.ZipFile(result, "w") as result_zip:
        for item in source_zip.infolist():
            data = source_zip.read(item.filename)
            if item.filename.startswith("word/media/"):
                # Сохраняем корректный PNG, но меняем его пиксельное содержимое.
                changed_image = tmp_path / "changed.png"
                Image.new("RGB", (20, 20), (190, 30, 40)).save(changed_image)
                data = changed_image.read_bytes()
            result_zip.writestr(item, data)

    report = compare_docx(original, result)
    assets_check = next(check for check in report.checks if check.level == "assets")
    assert assets_check.passed is False
    assert any("Изменилось содержимое вложения" in detail for detail in assets_check.details)


def test_force_on_inline_picture_paragraph_is_detected(tmp_path: Path) -> None:
    from PIL import Image

    source = tmp_path / "mixed_image_text.docx"
    no_force_output = tmp_path / "mixed_no_force.docx"
    force_output = tmp_path / "mixed_force.docx"
    image_path = tmp_path / "inline.png"
    Image.new("RGB", (24, 24), (30, 100, 180)).save(image_path)

    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("Текст до ")
    paragraph.add_run().add_picture(str(image_path))
    paragraph.add_run(" текст после")
    document.save(source)

    edits = extract(source)
    apply_edits(source, no_force_output, edits, force=False)
    apply_edits(source, force_output, edits, force=True)

    no_force_report = compare_docx(source, no_force_output)
    force_report = compare_docx(source, force_output)

    assert no_force_report.ok, no_force_report.to_markdown()
    assert force_report.has_differences, force_report.to_markdown()
    xml_check = next(check for check in force_report.checks if check.level == "xml")
    assert xml_check.passed is False
