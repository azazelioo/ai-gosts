"""All document-parser scenarios A–F, collected from a single test module."""

from __future__ import annotations

from collections import Counter
import hashlib
import importlib.util
import inspect
from pathlib import Path
import json
import os
import shutil
import threading
from zipfile import BadZipFile

import psutil
import pytest
from docx import Document
from docx.opc.exceptions import PackageNotFoundError

from app.parsing import apply_edits, extract
from tests.parser_support.case_report import CaseReport, reported
from tests.parser_support.docx_comparator import compare_docx
from tests.qa_ace.catalog import MANUAL, REPORT, ROOT, case_id, cases, fixture_path
from tests.qa_ace.comparators import compare
from tests.qa_ace.comparators.package import Package, formatting, paragraph_text, qn

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_ROOT = Path(__file__).parent / "fixtures" / "parsing"
REPORTS_ROOT = Path(os.getenv("PARSER_TEST_REPORTS", REPOSITORY_ROOT / "test-results" / "parsing"))
RENDER_COMPARISON = os.getenv("PARSER_COMPARE_RENDER", "0").lower() in {"1", "true", "yes"}
BLOCK_F_RESULTS = REPOSITORY_ROOT / "test-results" / "parsing" / "block_f"
FIXTURES = FIXTURES_ROOT / "block_d"
CASE_30_FILES = sorted(FIXTURES.rglob("case_30*.docx"))


# Shared fixtures. Only A/C/E tests request the tuple-based source/memory fixtures.
@pytest.fixture(scope="session")
def api():
    import app.parsing as parsing

    names = ("parse", "save", "load", "extract", "apply_edits", "check_assets")
    interfaces = {n: str(inspect.signature(getattr(parsing, n))) for n in names}
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "interfaces.json").write_text(json.dumps(interfaces, indent=2), encoding="utf8")
    return parsing


@pytest.fixture
def src(case, tmp_path):
    n, v = case
    path = fixture_path(n, v)
    if not path.exists() and (n, v) in MANUAL:
        pytest.skip(MANUAL[n, v] + " Путь: " + str(path.relative_to(ROOT)))
    if not path.exists() and n == 41:
        pytest.skip(f"Большой образец отсутствует: {path}. Загрузите его с Яндекс Диска.")
    assert path.is_file(), f"Не найден образец {path}"
    if n == 42:
        directory = tmp_path
        while len(str((directory / path.name).resolve())) < 300:
            directory = directory / "Проверка длинного пути"
        directory.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copyfile(path, directory / path.name))
    return path


@pytest.fixture
def detail(request):
    return request.node.qa


@pytest.fixture
def memory(case, detail):
    if case[0] not in (11, 41):
        yield
        return
    process = psutil.Process()
    peak = [0]
    stop = threading.Event()

    def sample():
        rss = process.memory_info().rss
        for child in process.children(recursive=True):
            try:
                rss += child.memory_info().rss
            except psutil.NoSuchProcess:
                continue
        peak[0] = max(rss, peak[0])

    def monitor():
        while not stop.wait(0.05):
            sample()

    sample()
    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        sample()
        detail["rss_peak_mib"] = round(peak[0] / 2**20, 2)


@pytest.fixture
def case_output_dir(request: pytest.FixtureRequest) -> Path:
    case_dir = BLOCK_F_RESULTS / request.node.name
    if case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True, exist_ok=True)
    return case_dir


@pytest.fixture
def case_report(request: pytest.FixtureRequest, case_output_dir: Path) -> CaseReport:
    return CaseReport(request.node.name, case_output_dir)


# A/C/E: text, tables and document sources.

NEG = {"corrupt", "encrypted", "docm", "dotx"}
ROUND = [c for c in cases(1, 42) if c[1] not in NEG]


@pytest.mark.parametrize("case", ROUND, ids=case_id)
@pytest.mark.parametrize("force", [False, True], ids=["normal", "force"])
def test_roundtrip(case, force, src, api, memory, tmp_path, detail, request):
    n, v = case

    def digest():
        with src.open("rb") as f:
            return hashlib.file_digest(f, "sha256").digest()

    initial = digest()
    text = api.extract(str(src))
    dst = src.with_name("Изменённый отчёт.docx") if n == 42 else tmp_path / src.name
    if force:
        written = api.apply_edits(str(src), str(dst), text, force=True)
    else:
        written = api.apply_edits(str(src), str(dst), text)
    assert Path(written) == dst and initial == digest()
    visual = request.config.getoption("--visual") and not request.config.getoption("--no-visual")
    label = f"{n:02d}-{v}-" + ("force" if force else "normal")
    result = compare(src, dst, visual=visual, shots=REPORT / "screenshots" / label)
    result["check_assets"] = (
        api.check_assets(str(src), str(dst)) if dst.exists() else None
    )

    if result["visual"]:
        pages = result["visual"]["pages"]
        result["metrics"]["max_changed_pixel_fraction"] = max(
            (p["changed_pixel_fraction"] for p in pages), default=0
        )
        result["metrics"]["page_counts"] = result["visual"]["count"]
        for page in pages:
            if page.get("screenshot"):
                page["screenshot"] = (
                    Path(page["screenshot"]).relative_to(REPORT).as_posix()
                )
    path = REPORT / "details" / (label + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf8"
    )
    diff = result["differences"]
    detail.update(
        metric=json.dumps(result["metrics"]),
        level=", ".join(dict.fromkeys(d["level"] for d in diff))
        or ("1–7" if visual else "1–6"),
        details=str(path.relative_to(REPORT)),
        visual="включён" if visual else "отключён",
    )
    if result["visual"]:
        images = [
            m["screenshot"] for m in result["visual"]["pages"] if m.get("screenshot")
        ]
        if images:
            detail["screenshot"] = images[0]
    # Сообщения штатного check_assets могут касаться пустых .rels.
    # Они доступны в JSON и отчёте, решение о сохранности принимает семантическая проверка.
    if result["check_assets"]:
        detail["check_assets"] = " | ".join(result["check_assets"])
    assert not diff, diff[:4]


@pytest.mark.parametrize("case", ROUND, ids=case_id)
def test_extract(case, src, api, memory, detail):
    pkg = Package(src)
    # По контракту extract возвращает непустые абзацы. Пустые сравнивает roundtrip.
    # Для скрытого содержимого состояние файла проверяет отдельный roundtrip.
    want = Counter(
        value
        for root in pkg.stories().values()
        for p in root.iter(qn("w:p"))
        if (value := paragraph_text(p)).strip()
    )
    result = api.extract(str(src))
    assert isinstance(result, dict)
    got = Counter(result.values())
    missing, extra = want - got, got - want
    detail.update(
        level="extract",
        metric=json.dumps({"missing": missing.total(), "extra": extra.total()}),
    )
    assert not missing and not extra, (
        [(str(t)[:80], k) for t, k in list(missing.items())[:8]],
        [(str(t)[:80], k) for t, k in list(extra.items())[:8]],
    )


@pytest.mark.parametrize("case", [(40, v) for v in sorted(NEG)], ids=case_id)
@pytest.mark.parametrize("force", [False, True])
def test_rejected(case, force, src, api, tmp_path):
    dst = tmp_path / "output.docx"
    for fn, args, kwargs in [
        (api.extract, (str(src),), {}),
        (api.apply_edits, (str(src), str(dst), {}), {"force": force} if force else {}),
    ]:
        expected = (
            KeyError
            if case[1] in {"docm", "dotx"}
            else (BadZipFile, PackageNotFoundError, ValueError)
        )
        with pytest.raises(expected) as caught:
            fn(*args, **kwargs)
        if expected is KeyError:
            assert caught.value.args == (src.suffix,)
        assert not dst.exists()


class KnownDeviation(AssertionError):
    pass


@pytest.mark.parametrize("case", [(1, "base"), (39, "base")], ids=case_id)
@pytest.mark.xfail(raises=KnownDeviation, reason="Конкретный ожидаемый признак из ТЗ")
def test_known(case, src, api, tmp_path, detail):
    n = case[0]
    texts = api.extract(str(src))
    if n == 39:
        missing = {"SDT body", "SDT header"} - set(texts.values())
        detail.update(level="extract", metric=", ".join(sorted(missing)))
        if missing:
            raise KnownDeviation("Пропуски extract: " + ", ".join(sorted(missing)))
        return

    detail.update(mode="force", level="formatting")
    dst = tmp_path / "result.docx"
    api.apply_edits(str(src), str(dst), texts, force=True)
    a, b = Package(src), Package(dst)
    left = formatting(a)[a.main][0][1]
    right = formatting(b)[b.main][0][1]
    detail["metric"] = f"Фрагменты с собственным оформлением: {len(left)} → {len(right)}"
    if len(left) > 1 and right == [(left[0][0], "".join(s for _, s in left))]:
        raise KnownDeviation("Весь текст получил формат первого run")
    assert left == right, "Другое изменение оформления"


# B/D: all supplied document roundtrips and first/even page headers.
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
def test_docx_roundtrip_preserves_original(case: Path | None, force: bool, request) -> None:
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
    request.node.qa.update(
        details=str((report_dir / "report.json").resolve()),
        details_md=str((report_dir / "report.md").resolve()),
    )

    assert report.ok, (
        f"Документ {relative_case} изменился в режиме {mode}.\n"
        f"{report.to_markdown()}\n"
        f"Полный отчёт: {report_dir / 'report.md'}"
    )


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


# F43–F45: editing dictionaries, special characters and positional IDs.
def _make_three_paragraph_docx(path: Path) -> None:
    document = Document()
    document.add_paragraph("Первый абзац")
    document.add_paragraph("Второй абзац")
    document.add_paragraph("Третий абзац")
    document.save(path)


@reported
def test_case_43_empty_unknown_partial_and_empty_string_edits(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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


@reported
def test_case_44_tabs_and_newlines_are_written_literally(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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


@reported
def test_case_45_changed_source_can_shift_paragraph_ids(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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


# F46–F50: Docling parsing, persistence and image assets.
def _require_docling() -> None:
    if (
        importlib.util.find_spec("docling") is None
        or importlib.util.find_spec("docling_core") is None
    ):
        pytest.skip("Для тестов 46–50 установите Docling: uv sync --frozen --extra parser.")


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


@reported
def test_case_46_parse_is_deterministic(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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


@reported
def test_case_47_save_then_load_preserves_markdown(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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


@reported
def test_case_48_load_works_after_moving_markup_and_assets(
    case_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    case_report: CaseReport,
) -> None:
    report = case_report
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


@reported
def test_case_49_two_saves_do_not_overwrite_each_other(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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


@reported
def test_case_50_save_load_document_without_images_or_tables(
    case_output_dir: Path,
    case_report: CaseReport,
) -> None:
    report = case_report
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
