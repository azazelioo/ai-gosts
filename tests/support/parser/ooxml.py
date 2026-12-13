"""Создание небольших проверяемых фрагментов OOXML."""

from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image

REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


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
