"""Независимое чтение пакета. Идентификаторы связей локальны для части."""

import hashlib
import posixpath
from collections import Counter
from urllib.parse import unquote
from zipfile import ZipFile
from lxml import etree as E
from ..ooxml import W, M, qn

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WORD14 = "http://schemas.microsoft.com/office/word/2010/wordml"
TEXT = {qn("w:t"), qn("w:delText"), qn("m:t"), qn("w:instrText")}
SPECIAL = {
    qn("w:tab"): "\t",
    qn("w:br"): "\n",
    qn("w:cr"): "\n",
    qn("w:noBreakHyphen"): "‑",
    qn("w:softHyphen"): "\xad",
}
NS = {"w": W, "m": M}


def owner(name):
    if name == "_rels/.rels":
        return ""
    folder, file = posixpath.split(name)
    return posixpath.join(posixpath.dirname(folder), file[:-5])


class Package:
    def __init__(self, path):
        self.xml = {}
        self.path = path
        self.binary_names = set()
        self.rels = {}
        self.invalid = []
        with ZipFile(path) as z:
            files = [i for i in z.infolist() if not i.is_dir()]
            names = {i.filename for i in files}
            if len(names) != len(files):
                raise ValueError("Повторяющиеся имена ZIP")
            for name in ["[Content_Types].xml", "_rels/.rels"]:
                if name not in names:
                    raise ValueError("Отсутствует " + name)
            for info in files:
                name = info.filename
                with z.open(info) as file:
                    if (
                        name.endswith((".xml", ".rels"))
                        or name == "[Content_Types].xml"
                    ):
                        parser = E.XMLParser(
                            resolve_entities=False,
                            no_network=True,
                            remove_comments=True,
                        )
                        self.xml[name] = E.parse(file, parser).getroot()
                    else:
                        self.binary_names.add(name)
        for name, root in self.xml.items():
            if not name.endswith(".rels"):
                continue
            parent = owner(name)
            rels = {}
            for rel in root:
                rid = rel.get("Id")
                mode = rel.get("TargetMode", "Internal")
                target = rel.get("Target")
                if mode == "Internal":
                    dest, sep, frag = target.partition("#")
                    dest = posixpath.normpath(
                        posixpath.join(posixpath.dirname(parent), unquote(dest))
                    ).lstrip("/")
                    if dest not in names:
                        self.invalid.append((parent, rid, dest))
                    target = dest + sep + frag
                if rid in rels:
                    self.invalid.append((parent, rid, "duplicate"))
                rels[rid] = (rel.get("Type"), mode, target)
            self.rels[parent] = rels
        main = [
            r[2]
            for r in self.rels.get("", {}).values()
            if r[0].endswith("/officeDocument")
        ]
        if (
            len(main) != 1
            or main[0] not in self.xml
            or self.xml[main[0]].tag != qn("w:document")
        ):
            raise ValueError("Некорректная главная часть DOCX")
        self.main = main[0]
        for name, root in self.xml.items():
            for e in root.iter():
                for key, value in e.attrib.items():
                    if key.startswith("{" + R + "}") and value not in self.rels.get(
                        name, {}
                    ):
                        self.invalid.append((name, value, "отсутствует связь"))

    @property
    def binary(self):
        # Читаем и хешируем медиаданные лишь на шестом уровне проверки.
        values = {}
        with ZipFile(self.path) as z:
            for name in self.binary_names:
                with z.open(name) as f:
                    values[name] = hashlib.file_digest(f, "sha256").hexdigest()
        return values

    def stories(self):
        return {
            k: v
            for k, v in self.xml.items()
            if v.tag
            in {
                qn("w:" + t)
                for t in ("document", "hdr", "ftr", "comments", "footnotes", "endnotes")
            }
        }


def paragraph_text(p):
    # Вложенный абзац текстового поля учитывается отдельно.
    def visit(e):
        if e.tag == qn("w:p"):
            return ""
        if e.tag in TEXT:
            return e.text or ""
        if e.tag == qn("w:br") and e.get(qn("w:type")) in ("page", "column"):
            # Разрывы вёрстки остаются в XML, текстовый API не обязан возвращать перевод строки.
            return ""
        if e.tag in SPECIAL:
            return SPECIAL[e.tag]
        return "".join(visit(child) for child in e)

    return "".join(visit(e) for e in p)


def story_text(pkg):
    return {
        name: [paragraph_text(p) for p in root.iter(qn("w:p"))]
        for name, root in pkg.stories().items()
    }


def signature(e, rels):
    attrs = []
    for k, v in sorted(e.attrib.items()):
        if (
            k == qn("xml:space")
            and e.tag in TEXT
            and (e.text or "").strip() == (e.text or "")
        ):
            continue
        if k.startswith("{" + W + "}rsid") or k in (
            "{" + WORD14 + "}paraId",
            "{" + WORD14 + "}textId",
        ):
            continue
        if k.startswith("{" + R + "}"):
            v = rels.get(v, v)
        if k in ("{" + MC + "}Ignorable", "Requires"):
            v = tuple(sorted(e.nsmap.get(prefix, prefix) for prefix in v.split()))
        attrs.append((k, v))
    txt = e.text or ""
    if e.tag not in TEXT and not txt.strip():
        txt = ""
    children = [signature(c, rels) for c in e]
    if e.tag.endswith("}Types"):
        children.sort(key=repr)
    return (e.tag, tuple(attrs), txt, tuple(children))


def structure(pkg):
    tags = {
        qn("w:" + s)
        for s in (
            "p",
            "tbl",
            "tr",
            "tc",
            "sdt",
            "sdtContent",
            "sectPr",
            "drawing",
            "object",
            "pict",
            "hyperlink",
            "bookmarkStart",
            "bookmarkEnd",
            "ins",
            "del",
            "fldSimple",
            "txbxContent",
        )
    }

    def walk(e):
        kids = tuple(x for c in e for x in walk(c))
        return [(e.tag, kids)] if e.tag in tags else kids

    return {name: walk(root) for name, root in pkg.stories().items()}


def formatting(pkg):
    result = {}
    for name, root in pkg.stories().items():
        rows = []
        for p in root.iter(qn("w:p")):
            pp = p.find(qn("w:pPr"))
            spans = []
            for run in p.xpath(".//w:r", namespaces=NS):
                if next(run.iterancestors(qn("w:p"))) is not p:
                    continue
                style = run.find(qn("w:rPr"))
                key = signature(style, {}) if style is not None else None
                value = paragraph_text(run)
                if not value:
                    continue
                if spans and spans[-1][0] == key:
                    spans[-1] = (key, spans[-1][1] + value)
                else:
                    spans.append((key, value))
            rows.append((signature(pp, {}) if pp is not None else None, spans))
        result[name] = rows
    return result


def normalized_xml(pkg, name):
    from copy import deepcopy

    if name == "[Content_Types].xml":
        # Эквивалентны Override и Default, задающие один тип для существующей части.
        types = pkg.xml[name]
        defaults = {
            el.get("Extension").lower(): el.get("ContentType")
            for el in types
            if el.get("Extension")
        }
        overrides = {
            el.get("PartName").lstrip("/"): el.get("ContentType")
            for el in types
            if el.get("PartName")
        }
        entries = (pkg.xml.keys() | pkg.binary_names) - {name}
        return tuple(
            sorted(
                (
                    part,
                    overrides.get(part, defaults.get(part.rsplit(".", 1)[-1].lower())),
                )
                for part in entries
                if not (part.endswith(".rels") and not len(pkg.xml[part]))
            )
        )
    root = deepcopy(pkg.xml[name])
    # Незначимые время сохранения, счётчик редакций и отметки сеанса Word.
    ignore = {
        "{http://purl.org/dc/terms/}modified",
        "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}revision",
        qn("w:rsids"),
    }
    for e in list(root.iter()):
        if e.tag in ignore:
            e.getparent().remove(e)
    # Word может разбить одинаково оформленный текст на несколько runs.
    for p in root.iter(qn("w:p")):
        previous = None
        for run in list(p):
            if run.tag != qn("w:r") or any(
                c.tag not in (qn("w:rPr"), qn("w:t")) for c in run
            ):
                previous = None
                continue
            pr = run.find(qn("w:rPr"))
            key = signature(pr, {}) if pr is not None else None
            texts = run.findall(qn("w:t"))
            # Сохраняем потенциально значимую потерю xml:space на краю текста.
            if any(
                (t.text or "").strip(" ") != (t.text or "")
                and t.get(qn("xml:space")) != "preserve"
                for t in texts
            ):
                previous = None
                continue
            value = "".join(t.text or "" for t in texts)
            if not value:
                if pr is None:
                    p.remove(run)
                previous = None
                continue
            if previous is not None and previous[0] == key:
                text = previous[1]
                text.text += value
                p.remove(run)
            else:
                for t in run.findall(qn("w:t")):
                    run.remove(t)
                text = E.SubElement(run, qn("w:t"))
                text.text = value
                previous = (key, text)
            if text.text.strip(" ") != text.text:
                text.set(qn("xml:space"), "preserve")
    return signature(root, pkg.rels.get(name, {}))


def relationships(pkg):
    return {k: Counter(v.values()) for k, v in pkg.rels.items() if v}
