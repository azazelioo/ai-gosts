from itertools import zip_longest
from zipfile import BadZipFile
from pathlib import Path
import subprocess
from .package import (
    Package,
    story_text,
    structure,
    formatting,
    normalized_xml,
    relationships,
)
from .visual import compare_pages


def first_delta(a, b, path=""):
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        for i, (x, y) in enumerate(zip_longest(a, b)):
            if x != y:
                return first_delta(x, y, f"{path}/{i}")
    return {"location": path, "before": str(a)[:180], "after": str(b)[:180]}


def compare_structure(src, dst, *, visual=True, shots=None):
    """Все уровни продолжаются после смыслового расхождения. Ошибка чтения останавливает сравнение."""
    result = {"differences": [], "metrics": {}, "visual": None}

    def record(level, part, a, b):
        result["differences"].append(dict(level=level, part=part, **first_delta(a, b)))

    def mappings(level, a, b):
        changed = 0
        for k in sorted(a.keys() | b.keys()):
            if a.get(k) != b.get(k):
                changed += 1
                record(level, k, a.get(k), b.get(k))
        result["metrics"][level] = changed

    loaded = []
    for path in [src, dst]:
        try:
            loaded.append(Package(path))
        except Exception as exc:
            record(
                "validity", str(path), "Читаемый DOCX", f"{type(exc).__name__}: {exc}"
            )
            return result
    a, b = loaded
    result["metrics"]["validity"] = 2
    for level, view in [
        ("text", story_text),
        ("structure", structure),
        ("formatting", formatting),
    ]:
        mappings(level, view(a), view(b))
    count = 0
    for name in sorted(a.xml.keys() | b.xml.keys()):
        if name.endswith(".rels"):
            continue
        left = normalized_xml(a, name) if name in a.xml else None
        right = normalized_xml(b, name) if name in b.xml else None
        if left != right:
            count += 1
            record("xml", name, left, right)
    result["metrics"]["xml"] = count
    try:
        mappings("assets", a.binary, b.binary)
    except (OSError, ValueError, BadZipFile) as exc:
        record("assets", "ZIP", "Читаемые вложения", str(exc))
        return result
    mappings("relationships", relationships(a), relationships(b))
    if a.invalid or b.invalid:
        record("invalid_relationships", "OPC", a.invalid, b.invalid)
    if visual:
        if shots is None:
            raise ValueError("Нужен каталог для снимков")
        try:
            result["visual"] = compare_pages(Path(src), Path(dst), Path(shots))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            record("render_error", "LibreOffice/PDF", "Два успешных рендера", str(exc))
            return result
        if result["visual"]["differences"]:
            record("visual", "PDF", [], result["visual"]["differences"])
    return result
