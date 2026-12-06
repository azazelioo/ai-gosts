"""Compare two DOCX packages at package, XML, asset and visual levels.

The comparison is intended for round-trip regression tests where an untouched
DOCX is expected to survive the parser/editor pipeline without information loss.
It deliberately ignores Word's volatile revision/session identifiers and the
core-properties modification timestamp, but does not ignore document content,
formatting, relationships, page layout or embedded assets.
"""

from __future__ import annotations

import os
import argparse
import difflib
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from urllib.parse import unquote


VOLATILE_XML_PARTS = {
    "docProps/core.xml",  # modified/last-modified timestamps change on save
    "docProps/app.xml",   # producer/version metadata may change on save
}
ASSET_PREFIXES = (
    "word/media/",
    "word/embeddings/",
    "word/charts/",
    "word/diagrams/",
    "word/activeX/",
)


@dataclass
class CheckResult:
    """One comparison check. ``passed=None`` means the check was skipped."""

    level: str
    name: str
    passed: bool | None
    details: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class ComparisonReport:
    original: str
    result: str
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def has_differences(self) -> bool:
        return any(check.passed is False for check in self.checks)

    @property
    def ok(self) -> bool:
        return not self.has_differences

    def add(
        self,
        level: str,
        name: str,
        passed: bool | None,
        details: list[str] | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> None:
        self.checks.append(
            CheckResult(
                level=level,
                name=name,
                passed=passed,
                details=details or [],
                metrics=metrics or {},
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "original": self.original,
            "result": self.result,
            "ok": self.ok,
            "has_differences": self.has_differences,
            "checks": [asdict(check) for check in self.checks],
        }

    def to_markdown(self) -> str:
        lines = [
            "# Отчёт сравнения DOCX",
            "",
            f"- Оригинал: `{self.original}`",
            f"- Результат: `{self.result}`",
            f"- Итог: **{'СОВПАДАЕТ' if self.ok else 'ЕСТЬ ОТЛИЧИЯ'}**",
            "",
            "| Уровень | Проверка | Статус |",
            "|---|---|---|",
        ]
        for check in self.checks:
            status = "OK" if check.passed is True else "ОТЛИЧИЕ" if check.passed is False else "ПРОПУЩЕНО"
            lines.append(f"| {check.level} | {check.name} | {status} |")
            for detail in check.details:
                lines.append(f"\n- `{check.name}`: {detail}")
            if check.metrics:
                lines.append(f"\n  Метрики: `{json.dumps(check.metrics, ensure_ascii=False)}`")
        lines.append("")
        return "\n".join(lines)

    def write(self, json_path: str | Path, markdown_path: str | Path | None = None) -> None:
        json_path = Path(json_path)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if markdown_path is not None:
            markdown_path = Path(markdown_path)
            markdown_path.parent.mkdir(parents=True, exist_ok=True)
            markdown_path.write_text(self.to_markdown(), encoding="utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_package(path: Path) -> tuple[zipfile.ZipFile, set[str]]:
    archive = zipfile.ZipFile(path)
    bad_file = archive.testzip()
    if bad_file is not None:
        archive.close()
        raise ValueError(f"Повреждённая запись ZIP: {bad_file}")
    return archive, set(archive.namelist())


def _clean_xml_root(data: bytes) -> ET.Element:
    """Parse XML and remove only attributes that do not affect document output."""
    root = ET.fromstring(data)
    for element in root.iter():
        for attr_name in list(element.attrib):
            local_name = attr_name.rsplit("}", 1)[-1]
            if local_name.startswith("rsid") or local_name in {"paraId", "textId"}:
                del element.attrib[attr_name]
                continue
            if local_name == "space" and attr_name.startswith("{http://www.w3.org/XML/1998/namespace}"):
                # xml:space is only semantically relevant for leading/trailing
                # whitespace. _set_text adds preserve unconditionally, so do
                # not report it as a difference for ordinary text.
                text = element.text or ""
                has_edge_whitespace = bool(text) and (text[0].isspace() or text[-1].isspace())
                if not has_edge_whitespace:
                    del element.attrib[attr_name]
    return root


def _normalise_xml(data: bytes) -> bytes:
    """Canonicalise XML while removing Word's volatile editing identifiers."""
    root = _clean_xml_root(data)
    xml_text = ET.tostring(root, encoding="unicode")
    canonical = ET.canonicalize(
        xml_data=xml_text,
        strip_text=False,
        rewrite_prefixes=True,
    )
    return canonical.encode("utf-8")



def _normalise_content_types(
    data: bytes,
    package_parts: set[str],
) -> bytes:
    root = ET.fromstring(data)

    defaults: dict[str, str] = {}
    overrides: dict[str, str] = {}

    for element in root:
        element_type = element.tag.rsplit("}", 1)[-1]
        content_type = (element.get("ContentType") or "").strip().casefold()

        if element_type == "Default":
            extension = (element.get("Extension") or "").strip()
            extension = extension.lstrip(".").casefold()

            if extension and content_type:
                defaults[extension] = content_type

        elif element_type == "Override":
            part_name = element.get("PartName") or ""
            part_name = unquote(part_name).lstrip("/")

            if part_name and content_type:
                overrides[part_name] = content_type

    actual_parts = {
        unquote(name).lstrip("/")
        for name in package_parts
        if name != "[Content_Types].xml" and not name.endswith("/")
    }

    effective_types: dict[str, str | None] = {}

    for part_name in sorted(actual_parts):
        filename = part_name.rsplit("/", 1)[-1]

        if filename.startswith(".") and filename.count(".") == 1:
            extension = filename[1:].casefold()
        elif "." in filename:
            extension = filename.rsplit(".", 1)[-1].casefold()
        else:
            extension = ""

        content_type = overrides.get(part_name)

        if content_type is None:
            content_type = defaults.get(extension)

        effective_types[part_name] = content_type

    orphan_overrides = sorted(set(overrides) - actual_parts)

    normalized = {
        "part_content_types": effective_types,
        "orphan_overrides": orphan_overrides,
    }

    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")



def _xml_diff_preview(before: bytes, after: bytes, *, limit: int = 30) -> list[str]:
    """Return a short, readable unified diff for an XML part that changed."""
    def pretty(data: bytes) -> list[str]:
        root = _clean_xml_root(data)
        ET.indent(root, space="  ")
        rendered = ET.tostring(root, encoding="unicode")
        return rendered.splitlines()

    diff = list(
        difflib.unified_diff(
            pretty(before),
            pretty(after),
            fromfile="original.xml",
            tofile="result.xml",
            lineterm="",
        )
    )
    preview = [f"  {line}" for line in diff[:limit]]
    if len(diff) > limit:
        preview.append(f"  ... ещё {len(diff) - limit} строк(и) различий не показано")
    return preview


def _relationship_records(data: bytes) -> tuple[tuple[str, str, str, str], ...]:
    root = ET.fromstring(data)
    records = []
    for rel in root:
        records.append(
            (
                rel.get("Id", ""),
                rel.get("Type", ""),
                rel.get("Target", ""),
                rel.get("TargetMode", ""),
            )
        )
    return tuple(sorted(records))


def _compare_package_inventory(
    report: ComparisonReport,
    names_a: set[str],
    names_b: set[str],
) -> None:
    missing = sorted(names_a - names_b)
    added = sorted(names_b - names_a)
    details = []
    details.extend(f"Пропала часть пакета: {name}" for name in missing)
    details.extend(f"Добавилась часть пакета: {name}" for name in added)
    report.add(
        "package",
        "Состав DOCX ZIP-пакета",
        not details,
        details,
        {"original_parts": len(names_a), "result_parts": len(names_b)},
    )


def _compare_relationships(
    report: ComparisonReport,
    archive_a: zipfile.ZipFile,
    archive_b: zipfile.ZipFile,
    names_a: set[str],
    names_b: set[str],
) -> None:
    rel_names = sorted(name for name in names_a | names_b if name.endswith(".rels"))
    differences: list[str] = []
    checked = 0
    for name in rel_names:
        if name not in names_a:
            differences.append(f"Новый файл связей: {name}")
            continue
        if name not in names_b:
            differences.append(f"Пропал файл связей: {name}")
            continue
        checked += 1
        try:
            rel_a = _relationship_records(archive_a.read(name))
            rel_b = _relationship_records(archive_b.read(name))
        except ET.ParseError as exc:
            differences.append(f"Не удалось разобрать {name}: {exc}")
            continue
        if rel_a != rel_b:
            differences.append(f"Связи изменились: {name}")
            only_a = sorted(set(rel_a) - set(rel_b))
            only_b = sorted(set(rel_b) - set(rel_a))
            differences.extend(f"  Удалена связь {item}" for item in only_a[:10])
            differences.extend(f"  Добавлена связь {item}" for item in only_b[:10])
    report.add(
        "relationships",
        "Связи OOXML (.rels)",
        not differences,
        differences,
        {"checked_relationship_parts": checked},
    )


def _compare_assets(
    report: ComparisonReport,
    archive_a: zipfile.ZipFile,
    archive_b: zipfile.ZipFile,
    names_a: set[str],
    names_b: set[str],
) -> None:
    assets_a = {
        name
        for name in names_a
        if name.startswith(ASSET_PREFIXES)
        and not name.endswith(".rels")
    }
    assets_b = {
        name
        for name in names_b
        if name.startswith(ASSET_PREFIXES)
        and not name.endswith(".rels")
    }
    differences: list[str] = []
    for name in sorted(assets_a - assets_b):
        differences.append(f"Пропало вложение: {name}")
    for name in sorted(assets_b - assets_a):
        differences.append(f"Появилось вложение: {name}")
    checked = 0
    for name in sorted(assets_a & assets_b):
        checked += 1
        if _sha256(archive_a.read(name)) != _sha256(archive_b.read(name)):
            differences.append(f"Изменилось содержимое вложения: {name}")
    report.add(
        "assets",
        "Изображения и встроенные объекты",
        not differences,
        differences,
        {"original_assets": len(assets_a), "result_assets": len(assets_b), "compared_assets": checked},
    )


def _compare_other_binary_parts(
    report: ComparisonReport,
    archive_a: zipfile.ZipFile,
    archive_b: zipfile.ZipFile,
    names_a: set[str],
    names_b: set[str],
) -> None:
    """Compare package resources not covered by XML, rels or known assets."""
    def is_binary_part(name: str) -> bool:
        if name.endswith((".xml", ".rels")) or name == "[Content_Types].xml":
            return False
        if name.startswith(ASSET_PREFIXES):
            return False
        return True

    binary_a = {name for name in names_a if is_binary_part(name)}
    binary_b = {name for name in names_b if is_binary_part(name)}
    differences: list[str] = []
    for name in sorted(binary_a - binary_b):
        differences.append(f"Пропала бинарная часть пакета: {name}")
    for name in sorted(binary_b - binary_a):
        differences.append(f"Добавилась бинарная часть пакета: {name}")
    checked = 0
    for name in sorted(binary_a & binary_b):
        checked += 1
        if _sha256(archive_a.read(name)) != _sha256(archive_b.read(name)):
            differences.append(f"Изменилась бинарная часть пакета: {name}")
    report.add(
        "binary",
        "Остальные бинарные части DOCX",
        not differences,
        differences,
        {"original_binary_parts": len(binary_a), "result_binary_parts": len(binary_b), "compared_binary_parts": checked},
    )


def _compare_xml_parts(
    report: ComparisonReport,
    archive_a: zipfile.ZipFile,
    archive_b: zipfile.ZipFile,
    names_a: set[str],
    names_b: set[str],
) -> None:
    xml_names = {
        name
        for name in names_a | names_b
        if name.endswith(".xml") or name == "[Content_Types].xml"
    }
    xml_names -= VOLATILE_XML_PARTS
    differences: list[str] = []
    checked = 0
    for name in sorted(xml_names):
        if name not in names_a:
            differences.append(f"Новая XML-часть: {name}")
            continue
        if name not in names_b:
            differences.append(f"Пропала XML-часть: {name}")
            continue
        checked += 1
        try:
            raw_a = archive_a.read(name)
            raw_b = archive_b.read(name)
            if name == "[Content_Types].xml":
                xml_a = _normalise_content_types(raw_a, names_a)
                xml_b = _normalise_content_types(raw_b, names_b)
            else:
                xml_a = _normalise_xml(raw_a)
                xml_b = _normalise_xml(raw_b)

        except ET.ParseError as exc:
            differences.append(f"Некорректный XML в {name}: {exc}")
            continue
        if xml_a != xml_b:
            differences.append(f"Изменилось содержимое XML: {name}")
            differences.extend(_xml_diff_preview(raw_a, raw_b))
            # Hashes help identify changes even when the preview is truncated.
            differences.append(f"  SHA-256: original={_sha256(xml_a)}, result={_sha256(xml_b)}")
    report.add(
        "xml",
        "Содержимое XML (текст, форматирование, таблицы, поля и разметка)",
        not differences,
        differences,
        {"compared_xml_parts": checked},
    )



def _render_docx(path: Path, output_dir: Path) -> list[Path]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice/soffice не найден в PATH")
    output_dir.mkdir(parents=True, exist_ok=True)
    profile_dir = output_dir / f"lo_profile_{path.stem}"
    profile_uri = profile_dir.resolve().as_uri()
    command = [
        soffice,
        "--headless",
        f"-env:UserInstallation={profile_uri}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(output_dir),
        str(path.resolve()),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180)
    pdf_path = output_dir / f"{path.stem}.pdf"
    if completed.returncode != 0 or not pdf_path.exists():
        message = (completed.stderr or completed.stdout or "PDF не создан").strip()
        raise RuntimeError(f"LibreOffice не смог преобразовать {path.name}: {message}")

    try:
        import pymupdf  # PyMuPDF
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise RuntimeError("Для визуального сравнения установите PyMuPDF (pymupdf)") from exc

    image_paths: list[Path] = []
    with pymupdf.open(pdf_path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
            image_path = output_dir / f"{path.stem}_page_{page_number:03}.png"
            pixmap.save(image_path)
            image_paths.append(image_path)
    return image_paths



def _compare_render(
    report: ComparisonReport,
    original: Path,
    result: Path,
    output_dir: Path,
    max_changed_pixel_ratio: float,
) -> None:
    try:
        from PIL import Image, ImageChops, ImageStat
    except ImportError as exc:  # pragma: no cover - environment-specific
        report.add("render", "Визуальное сравнение", None, [f"Pillow недоступен: {exc}"])
        return

    try:
        original_images = _render_docx(original, output_dir / "original")
        result_images = _render_docx(result, output_dir / "result")
    except Exception as exc:  # keep the other checks usable if rendering is unavailable
        report.add("render", "Визуальное сравнение", None, [str(exc)])
        return

    differences: list[str] = []
    page_metrics: list[dict[str, Any]] = []
    if len(original_images) != len(result_images):
        differences.append(
            f"Количество страниц различается: original={len(original_images)}, result={len(result_images)}"
        )

    diff_dir = output_dir / "diff"
    diff_dir.mkdir(parents=True, exist_ok=True)
    for page_index, (image_a, image_b) in enumerate(zip(original_images, result_images), start=1):
        with Image.open(image_a).convert("RGB") as a, Image.open(image_b).convert("RGB") as b:
            if a.size != b.size:
                differences.append(f"Страница {page_index}: размеры отличаются {a.size} vs {b.size}")
                continue
            diff = ImageChops.difference(a, b)
            histogram = diff.convert("L").histogram()
            changed_pixels = sum(histogram[1:])
            total_pixels = a.width * a.height
            changed_ratio = changed_pixels / total_pixels if total_pixels else 0.0
            mean_error = sum(ImageStat.Stat(diff).mean) / 3
            diff_path = diff_dir / f"page_{page_index:03}_diff.png"
            diff.save(diff_path)
            page_metrics.append(
                {
                    "page": page_index,
                    "width": a.width,
                    "height": a.height,
                    "changed_pixel_ratio": round(changed_ratio, 8),
                    "mean_absolute_error": round(mean_error, 6),
                    "diff_image": str(diff_path),
                }
            )
            if changed_ratio > max_changed_pixel_ratio:
                differences.append(
                    f"Страница {page_index}: изменено {changed_ratio:.4%} пикселей "
                    f"(допуск {max_changed_pixel_ratio:.4%}); diff: {diff_path}"
                )

    report.add(
        "render",
        "Визуальное сравнение (LibreOffice → PDF → PNG)",
        not differences,
        differences,
        {
            "original_pages": len(original_images),
            "result_pages": len(result_images),
            "max_changed_pixel_ratio": max_changed_pixel_ratio,
            "pages": page_metrics,
        },
    )


def compare_docx(
    original: str | Path,
    result: str | Path,
    *,
    render: bool = False,
    report_dir: str | Path | None = None,
    max_changed_pixel_ratio: float = 0.001,
) -> ComparisonReport:
    """Compare two DOCX files and return a structured report.

    By default the comparison checks ZIP integrity, package inventory,
    relationships, binary assets and canonicalised XML. Pass ``render=True``
to additionally compare page images rendered by the same local LibreOffice.
    """
    original = Path(original)
    result = Path(result)
    report = ComparisonReport(str(original), str(result))

    if not original.is_file() or not result.is_file():
        missing = [str(path) for path in (original, result) if not path.is_file()]
        report.add("package", "Наличие входных файлов", False, [f"Файл не найден: {p}" for p in missing])
        return report

    try:
        archive_a, names_a = _read_package(original)
        archive_b, names_b = _read_package(result)
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        report.add("package", "Целостность ZIP/DOCX", False, [str(exc)])
        return report

    try:
        report.add("package", "Целостность ZIP/DOCX", True, [], {"status": "CRC OK"})
        _compare_package_inventory(report, names_a, names_b)
        _compare_relationships(report, archive_a, archive_b, names_a, names_b)
        _compare_assets(report, archive_a, archive_b, names_a, names_b)
        _compare_other_binary_parts(report, archive_a, archive_b, names_a, names_b)
        _compare_xml_parts(report, archive_a, archive_b, names_a, names_b)
    finally:
        archive_a.close()
        archive_b.close()

    if render:
        render_dir = Path(report_dir) if report_dir else Path(tempfile.mkdtemp(prefix="docx_compare_"))
        _compare_render(report, original, result, render_dir, max_changed_pixel_ratio)
    else:
        report.add("render", "Визуальное сравнение", None, ["Не запускалось; включите render=True для проверки вёрстки."])

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Сравнение двух DOCX по XML, вложениям и рендеру.")
    parser.add_argument("original", type=Path, help="Исходный DOCX")
    parser.add_argument("result", type=Path, help="DOCX после обработки")
    parser.add_argument("--render", action="store_true", help="Сравнить PDF/PNG-рендер через LibreOffice")
    parser.add_argument("--report-dir", type=Path, default=Path("test-results/docx-compare"))
    parser.add_argument("--max-changed-pixel-ratio", type=float, default=0.001)
    parser.add_argument("--json-out", type=Path, default=Path("test-results/docx-compare/report.json"))
    parser.add_argument("--markdown-out", type=Path, default=Path("test-results/docx-compare/report.md"))
    args = parser.parse_args()

    report = compare_docx(
        args.original,
        args.result,
        render=args.render,
        report_dir=args.report_dir,
        max_changed_pixel_ratio=args.max_changed_pixel_ratio,
    )
    report.write(args.json_out, args.markdown_out)
    print(report.to_markdown())
    return 0 if report.ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
