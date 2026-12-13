"""Воспроизвести файлы из каталога сценариев: python -m tests.support.parser.generate_fixtures."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile
from docx import Document
from docx.shared import Inches, RGBColor
from .catalog import MANUAL, catalogued_fixtures, fixture_path
from .paths import FIXTURES_ROOT
from .ooxml import (
    REL,
    field,
    node,
    png,
    qn,
    rewrite,
    sub,
)

def make_text(d, n, v):
    p = d.add_paragraph()
    if n == 1:
        p.add_run("Жирный ").bold = True
        r = p.add_run("курсив")
        r.italic = True
        r.font.name = "Courier New"
        r.font.color.rgb = RGBColor.from_string("B40000")
    elif n == 2:
        d.add_paragraph("   ")
        d.add_paragraph()
    elif n in (3, 4):
        p.text = "  начало  середина\xa0конец  " if n == 3 else "лево\tправо\nниже"
    elif n == 5:
        for words in [
            ("", "Сайт", ""),
            ("до ", "ссылка", " после"),
            ("", "один", " + ", "два", ""),
        ]:
            p = d.add_paragraph()
            for i, word in enumerate(words):
                if i % 2:
                    h = sub(p._p, "w:hyperlink")
                    h.set(
                        qn("r:id"),
                        d.part.relate_to(
                            "https://example.org/" + str(i),
                            REL + "hyperlink",
                            is_external=True,
                        ),
                    )
                    sub(sub(h, "w:r"), "w:t").text = word
                else:
                    p.add_run(word)
    elif n == 6:
        sub(p._p, "w:bookmarkStart", id=0, name="Target")
        p.add_run("Раздел")
        sub(p._p, "w:bookmarkEnd", id=0)
        for code, value in [
            ("PAGE", "1"),
            ("DATE", "01.01.2025"),
            ("REF Target", "Раздел"),
            ("TOC", "Раздел 1"),
        ]:
            field(d.add_paragraph(), code, value)
    elif n == 7:
        sub(p._p, "w:bookmarkStart", id=0, name="Anchor")
        r = p.add_run("Выделено")
        sub(p._p, "w:bookmarkEnd", id=0)
        d.add_comment(r, "Комментарий редактора", author="QA")
    elif n == 8:
        for i, (tag, t) in enumerate([("ins", "добавлено"), ("del", "удалено")]):
            rev = sub(p._p, "w:" + tag, id=i, author="QA", date="2025-01-01T00:00:00Z")
            sub(sub(rev, "w:r"), "w:t" if i == 0 else "w:delText").text = t
    elif n == 9:
        p.text = "🙂 中文 e\u0301 ё & < >"
        p = d.add_paragraph()
        sub(p._p.get_or_add_pPr(), "w:bidi")
        r = p.add_run("العربية עברית")
        sub(r._r.get_or_add_rPr(), "w:rtl")
    elif n == 10:
        p.add_run("Формула ")
        sub(sub(sub(p._p, "m:oMath"), "m:r"), "m:t").text = "α+β"
    elif v == "long":
        p.text = "я" * 50000
    else:
        p.text = "Строка 0"
        for i in range(1, 10000):
            d.add_paragraph(f"Строка {i}")


def picture(p):
    return p.add_run().add_picture(png(), width=Inches(0.45))


def make_table(d, n):
    if n == 28:
        t = d.sections[0].header.add_table(2, 2, width=Inches(4))
    else:
        t = d.add_table(130 if n == 24 else 3, 3)
    for i, row in enumerate(t.rows):
        for j, cell in enumerate(row.cells):
            cell.text = f"Ячейка {i}.{j}"
    if n == 22:
        t.cell(0, 0).merge(t.cell(0, 1))
        t.cell(1, 2).merge(t.cell(2, 2))
    elif n == 23:
        for lev in range(2):
            t = t.cell(0, 0).add_table(1, 1)
            t.cell(0, 0).text = f"Уровень {lev + 2}"
    elif n == 24:
        sub(t.rows[0]._tr.get_or_add_trPr(), "w:tblHeader")
    elif n == 25:
        d.add_table(1, 1).cell(0, 0).text = "Последняя"
    elif n == 26:
        c = t.cell(1, 0)
        c.add_paragraph("Список", style="List Bullet")
        picture(c.add_paragraph())
    elif n == 27:
        t.autofit = False
        t.columns[0].width = Inches(0.8)
        for cell in t.columns[0].cells:
            cell.width = Inches(0.8)
        props = t.cell(0, 0)._tc.get_or_add_tcPr()
        sub(props, "w:textDirection", val="tbRl")
        sub(props, "w:shd", fill="F0CA80")
        sub(sub(props, "w:tcBorders"), "w:bottom", val="double", sz=12)


def make(n, v, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    d = Document()
    if n <= 11:
        make_text(d, n, v)
    elif 22 <= n <= 28:
        make_table(d, n)
    elif n == 39:
        for container in [d, d.sections[0].header]:
            p = container.add_paragraph()
            ctl = node("w:sdt")
            p._p.addprevious(ctl)
            sub(ctl, "w:sdtPr")
            sub(sub(sub(sub(ctl, "w:sdtContent"), "w:p"), "w:r"), "w:t").text = (
                "SDT body" if container is d else "SDT header"
            )
    elif n == 40 and v == "empty":
        pass
    elif n == 40 and v == "picture":
        picture(d.add_paragraph())
    elif n == 41:
        # Один реальный BMP хранится без ZIP-сжатия. Ручные разрывы задают 500 страниц.
        d.add_picture(png("BMP", (6000, 5900)), width=Inches(0.5))
        for i in range(500):
            p = d.add_paragraph(f"Страница {i + 1}")
            p.paragraph_format.page_break_before = bool(i)
    else:
        d.add_paragraph("Первый")
        d.add_paragraph("Второй")
        if n == 38:
            d.add_table(1, 1).cell(0, 0).text = "Данные"
        if n == 40 and v == "protected":
            sub(
                d.settings.element,
                "w:documentProtection",
                edit="readOnly",
                enforcement=1,
            )
    d.save(path)
    if n == 41:
        with ZipFile(path) as z:
            images = [k for k in z.namelist() if k.startswith("word/media/")]
        rewrite(path, {}, images)
        assert path.stat().st_size >= 100 * 1024**2
    if n == 40 and v == "docm":
        # Контейнер macro-enabled без кода VBA. Расширение проверяет диспетчер.
        with ZipFile(path) as z:
            name = "[Content_Types].xml"
            data = z.read(name).replace(
                b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
                b"application/vnd.ms-word.document.macroEnabled.main+xml",
            )
        rewrite(path, {name: data})
    if n == 40 and v == "dotx":
        with ZipFile(path) as z:
            name = "[Content_Types].xml"
            data = z.read(name).replace(
                b"wordprocessingml.document.main+xml",
                b"wordprocessingml.template.main+xml",
            )
        rewrite(path, {name: data})
    if n == 40 and v == "corrupt":
        path.write_bytes(path.read_bytes()[:100])
    if n == 40 and v == "encrypted":
        import msoffcrypto

        with path.open("rb") as src, path.with_suffix(".tmp").open("wb") as dest:
            msoffcrypto.OfficeFile(src).encrypt("qa-example", dest)
        path.with_suffix(".tmp").replace(path)
    if n == 38 and v == "libreoffice":
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            src = directory / "source.docx"
            shutil.copyfile(path, src)
            out = directory / "out"
            subprocess.run(
                [
                    "soffice",
                    "-env:UserInstallation=" + (directory / "profile").as_uri(),
                    "--headless",
                    "--convert-to",
                    "docx",
                    "--outdir",
                    str(out),
                    str(src),
                ],
                check=True,
                timeout=90,
            )
            shutil.copyfile(out / src.name, path)
    if n == 38 and v == "docx-js":
        subprocess.run(
            ["node", str(path.parent / "docx-js.cjs"), str(path)], check=True, timeout=60
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--force", action="store_true", help="Пересоздать автоматические образцы"
    )
    args = parser.parse_args()
    for n, v in catalogued_fixtures():
        path = fixture_path(n, v)
        if (n, v) in MANUAL or (path.exists() and not args.force):
            continue
        make(n, v, path)
        print(path.relative_to(FIXTURES_ROOT), flush=True)


if __name__ == "__main__":
    main()
