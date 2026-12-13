from io import BytesIO
from .ooxml import E, V, part, png, qn, sub


def workbook(d, p):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append(["Показатель", "Значение"])
    sheet.append(["Количество", 42])
    stream = BytesIO()
    book.save(stream)
    rid = part(
        d,
        "embeddings/Sheet1.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        stream.getvalue(),
        "package",
    )
    image = part(d, "media/preview.png", "image/png", png().read(), "image")
    obj = sub(p.add_run()._r, "w:object")
    shape = E.SubElement(
        obj, "{" + V + "}rect", id="_x0000_i1025", style="width:72pt;height:36pt"
    )
    E.SubElement(shape, "{" + V + "}imagedata", {qn("r:id"): image})
    E.SubElement(
        obj,
        "{urn:schemas-microsoft-com:office:office}OLEObject",
        {
            "Type": "Embed",
            "ProgID": "Excel.Sheet.12",
            "ShapeID": "_x0000_i1025",
            "DrawAspect": "Content",
            "ObjectID": "_100000001",
            qn("r:id"): rid,
        },
    )
