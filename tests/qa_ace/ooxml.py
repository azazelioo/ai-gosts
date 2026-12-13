"""Создание небольших проверяемых фрагментов OOXML."""

from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from lxml import etree as E
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.part import Part
from docx.opc.packuri import PackURI
from PIL import Image

REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CT = "application/vnd.openxmlformats-officedocument."
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
V = "urn:schemas-microsoft-com:vml"


def node(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


def sub(parent, tag, **attrs):
    e = node(tag, **attrs)
    parent.append(e)
    return e


def field(p, code, value):
    f = sub(p._p, "w:fldSimple", instr=code)
    sub(sub(f, "w:r"), "w:t").text = value


def part(document, name, mime, data, relation):
    p = Part(PackURI("/word/" + name), mime, data, document.part.package)
    return document.part.relate_to(p, REL + relation)


def png(fmt="PNG", size=(24, 16)):
    stream = BytesIO()
    im = Image.new("RGB", size, "#17658b")
    im.putpixel((0, 0), (255, 0, 0))
    im.save(stream, format=fmt)
    stream.seek(0)
    return stream


def rewrite(path, replacements, stored=()):
    # Одноимённые записи не дублируются при обновлении архива.
    dest = path.with_suffix(".tmp")
    with ZipFile(path) as src, ZipFile(dest, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            dst.writestr(
                name,
                replacements.get(name, src.read(name)),
                compress_type=ZIP_STORED if name in stored else ZIP_DEFLATED,
            )
    dest.replace(path)


def shape(p, kind, rid=None):
    pict = sub(p.add_run()._r, "w:pict")
    s = E.SubElement(
        pict,
        "{" + V + "}rect",
        id=kind,
        style="width:145pt;height:40pt",
        fillcolor="#dddddd",
    )
    if kind in ("Watermark", "Подложка"):
        s.set(
            "style",
            "position:absolute;width:240pt;height:60pt;z-index:-251654144;"
            "mso-position-horizontal:center;mso-position-vertical:center;rotation:315",
        )
    if rid:
        E.SubElement(s, "{" + V + "}imagedata", {qn("r:id"): rid})
    elif kind == "WordArt":
        s.tag = "{" + V + "}shape"
        E.SubElement(s, "{" + V + "}path", textpathok="t")
        E.SubElement(s, "{" + V + "}textpath", on="t", string="WordArt")
    else:
        box = E.SubElement(s, "{" + V + "}textbox")
        sub(sub(sub(sub(box, "w:txbxContent"), "w:p"), "w:r"), "w:t").text = kind


def notes(d):
    for kind in ["footnote", "endnote"]:
        root = E.Element(qn("w:" + kind + "s"), nsmap={"w": W})
        for idx, typ in [(-1, "separator"), (0, "continuationSeparator")]:
            n = sub(root, "w:" + kind, id=idx, type=typ)
            sub(sub(sub(n, "w:p"), "w:r"), "w:" + typ)
        n = sub(root, "w:" + kind, id=1)
        para = sub(n, "w:p")
        sub(sub(para, "w:r"), "w:" + kind + "Ref")
        sub(sub(para, "w:r"), "w:t").text = kind + " content"
        part(
            d,
            kind + "s.xml",
            CT + "wordprocessingml." + kind + "s+xml",
            E.tostring(root),
            kind + "s",
        )
        sub(d.add_paragraph("Ссылка ").add_run()._r, "w:" + kind + "Reference", id=1)


def floating(inline):
    a = inline
    a.tag = qn("wp:anchor")
    for k, v in dict(
        distT=0,
        distB=0,
        distL=0,
        distR=0,
        simplePos=0,
        relativeHeight=1,
        behindDoc=0,
        locked=0,
        layoutInCell=1,
        allowOverlap=1,
    ).items():
        a.set(k, str(v))
    pos = node("wp:simplePos")
    pos.set("x", "0")
    pos.set("y", "0")
    a.insert(0, pos)
    for i, (axis, ref) in enumerate([("H", "column"), ("V", "paragraph")], 1):
        pos = node("wp:position" + axis)
        pos.set("relativeFrom", ref)
        sub(pos, "wp:posOffset").text = "10000"
        a.insert(i, pos)
    wrap = node("wp:wrapSquare")
    wrap.set("wrapText", "bothSides")
    a.insert(a.index(a.find(qn("wp:docPr"))), wrap)
