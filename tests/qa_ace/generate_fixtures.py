"""Запуск из каталога проекта: python -m tests.generate_fixtures."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_BREAK
from docx.shared import Inches, RGBColor
from .catalog import FIX, MANUAL, cases, fixture_path
from .ooxml import (
    CT,
    REL,
    E,
    field,
    floating,
    node,
    notes,
    part,
    png,
    qn,
    rewrite,
    shape,
    sub,
)

MEDIA = Path(__file__).parent / "media"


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


def make_image(d, n, v):
    p = d.add_paragraph()
    if n in (12, 21):
        pic = picture(p)
        if n == 21:
            pic._inline.docPr.set("descr", "Синяя карточка")
    elif n == 13:
        for left, right in [("", "после"), ("слева", "справа"), ("до", "")]:
            p = d.add_paragraph()
            p.add_run(left)
            picture(p)
            p.add_run(right)
    elif n == 14:
        picture(p)
        floating(picture(p)._inline)
    elif n == 15:
        h = d.sections[0].header.paragraphs[0]
        pic = picture(h)
        rid = pic._inline.xpath(".//a:blip")[0].get(qn("r:embed"))
        shape(h, "Watermark", rid)
        picture(d.add_table(1, 1).cell(0, 0).paragraphs[0])
    elif n == 16:
        picture(p)
        picture(d.add_paragraph())
    elif n == 17:
        image = picture(p)._inline.xpath(".//a:blip")[0]
        rid = image.attrib.pop(qn("r:embed"))
        d.part.drop_rel(rid)
        image.set(
            qn("r:link"),
            d.part.relate_to("external.png", REL + "image", is_external=True),
        )
    elif n == 18:
        data = (
            png("GIF").read() if v == "gif" else (MEDIA / ("drawing." + v)).read_bytes()
        )
        mime = {
            "svg": "image/svg+xml",
            "emf": "image/x-emf",
            "wmf": "image/x-wmf",
            "gif": "image/gif",
        }[v]
        rid = part(d, "media/drawing." + v, mime, data, "image")
        shape(p, "Vector", rid)
    elif n == 19:
        for k in ["Textbox", "Shape text", "WordArt"]:
            shape(p, k)
    elif n == 20 and v == "excel":
        from .embedded import workbook

        workbook(d, p)
    elif n == 20:
        # Самодостаточная диаграмма с буквальными данными.
        chart = """<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:chart><c:plotArea><c:pieChart><c:ser><c:idx val="0"/><c:order val="0"/><c:val><c:numLit><c:formatCode>General</c:formatCode><c:ptCount val="2"/><c:pt idx="0"><c:v>3</c:v></c:pt><c:pt idx="1"><c:v>7</c:v></c:pt></c:numLit></c:val></c:ser></c:pieChart></c:plotArea></c:chart></c:chartSpace>"""
        rid = part(
            d, "charts/chart1.xml", CT + "drawingml.chart+xml", chart.encode(), "chart"
        )
        data = picture(p)._inline.xpath(".//a:graphicData")[0]
        pic = data[0]
        old = pic.xpath(".//a:blip")[0].get(qn("r:embed"))
        data.remove(pic)
        d.part.drop_rel(old)
        uri = "http://schemas.openxmlformats.org/drawingml/2006/chart"
        data.set("uri", uri)
        E.SubElement(data, "{" + uri + "}chart", {qn("r:id"): rid})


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


def make_layout(d, n):
    s = d.sections[0]
    d.add_paragraph("Основной текст")
    if n == 29:
        s = d.add_section()
        s.orientation = WD_ORIENT.LANDSCAPE
        s.page_width, s.page_height = Inches(12), Inches(8)
        s.left_margin = Inches(0.6)
        d.add_paragraph("Альбомный раздел")
    elif n == 30:
        s.different_first_page_header_footer = True
        d.settings.odd_and_even_pages_header_footer = True
        for prefix in ["", "first_page_", "even_page_"]:
            for kind in ["header", "footer"]:
                getattr(s, prefix + kind).paragraphs[0].text = prefix + kind
        for i in range(2):
            d.add_page_break()
            d.add_paragraph(str(i + 2))
    elif n == 31:
        s.header.paragraphs[0].text = "Общий заголовок"
        s = d.add_section()
        s.footer.is_linked_to_previous = False
        d.add_paragraph("Второй раздел")
    elif n == 32:
        for cols in [2, 3]:
            s = d.add_section()
            s._sectPr.find(qn("w:cols")).set(qn("w:num"), str(cols))
            d.add_paragraph("Колонка").add_run().add_break(WD_BREAK.COLUMN)
            d.add_paragraph("Следующая колонка")
        d.add_page_break()
    elif n == 33:
        for i, fmt in [(7, "lowerRoman"), (20, "decimal")]:
            s = d.add_section()
            sub(s._sectPr, "w:pgNumType", start=i, fmt=fmt)
            s.footer.is_linked_to_previous = False
            field(s.footer.paragraphs[0], "PAGE", str(i))
            d.add_paragraph("Номер внизу")
    elif n == 34:
        notes(d)
    elif n == 35:
        numbering = d.part.numbering_part.element
        a = node("w:abstractNum", abstractNumId=90)
        numbering.insert(numbering.index(numbering.find(qn("w:num"))), a)
        sub(a, "w:multiLevelType", val="multilevel")
        for i, fmt in enumerate(["decimal", "lowerLetter"]):
            lvl = sub(a, "w:lvl", ilvl=i)
            sub(lvl, "w:start", val=1)
            sub(lvl, "w:numFmt", val=fmt)
            sub(lvl, "w:lvlText", val="%1." if i == 0 else "%1.%2.")
        sub(sub(numbering, "w:num", numId=90), "w:abstractNumId", val=90)
        for i, level in enumerate([0, 1, 0]):
            if i == 2:
                d.add_table(1, 1).cell(0, 0).text = "Между пунктами"
            props = d.add_paragraph(f"Пункт {i}")._p.get_or_add_pPr()
            num = sub(props, "w:numPr")
            sub(num, "w:ilvl", val=level)
            sub(num, "w:numId", val=90)
    elif n == 36:
        style = d.styles.add_style("QA Derived", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = d.styles["Heading 2"]
        for i in range(1, 10):
            d.add_heading(f"Уровень {i}", level=i)
        d.add_paragraph("Наследник", style)
    elif n == 37:
        border = node("w:pgBorders", offsetFrom="page")
        s._sectPr.insert_element_before(border, "w:cols", "w:docGrid")
        for side in ["top", "left", "bottom", "right"]:
            sub(border, "w:" + side, val="single", sz=12, space=20, color="17365D")
        shape(s.header.paragraphs[0], "Подложка")


def make(n, v, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    d = Document()
    if n <= 11:
        make_text(d, n, v)
    elif n <= 21:
        make_image(d, n, v)
    elif n <= 28:
        make_table(d, n)
    elif n <= 37:
        make_layout(d, n)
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
        if n in (38, 46, 48):
            d.add_table(1, 1).cell(0, 0).text = "Данные"
        if n == 48:
            picture(d.add_paragraph())
        if n == 40 and v == "protected":
            sub(
                d.settings.element,
                "w:documentProtection",
                edit="readOnly",
                enforcement=1,
            )
    d.save(path)
    if n == 17:
        (path.parent / "external.png").write_bytes(png().read())
    if n == 36:
        with ZipFile(path) as z:
            name = "word/theme/theme1.xml"
            theme = E.fromstring(z.read(name))
        theme.xpath('//*[local-name()="accent1"]')[0][0].set("val", "157B64")
        rewrite(path, {name: E.tostring(theme)})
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
            ["node", str(MEDIA / "docx-js.cjs"), str(path)], check=True, timeout=60
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--force", action="store_true", help="Пересоздать автоматические образцы"
    )
    args = parser.parse_args()
    for n, v in cases(1, 50):
        path = fixture_path(n, v)
        if (n, v) in MANUAL or (path.exists() and not args.force):
            continue
        make(n, v, path)
        print(path.relative_to(FIX), flush=True)


if __name__ == "__main__":
    main()
