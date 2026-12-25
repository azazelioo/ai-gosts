"""Чтение и точечные правки DOCX без пересборки абзацев."""

from bisect import bisect_right
from collections.abc import Iterator
from difflib import SequenceMatcher
from itertools import accumulate
from os.path import commonprefix
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


_TEXT = qn("w:t")
_RUNS = {qn("w:r"), qn("m:r")}
_READ_ONLY = {qn("w:instrText"), qn("w:delText"), qn("m:t")}
_SPECIAL = {
    qn("w:tab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n",
    qn("w:noBreakHyphen"): "‑", qn("w:softHyphen"): "\xad",
}
_TOKENS = (_TEXT, *_READ_ONLY, *_SPECIAL)


def _walk(container, prefix: str) -> Iterator[tuple[str, Paragraph]]:
    for i, p in enumerate(container.paragraphs):
        yield f"{prefix}/p{i}", p
    # Отдельное пространство ID: добавление SDT не сдвигает старые body/pN.
    root = container._element.body if isinstance(container, DocxDocument) else container._element
    for i, p in enumerate(root.xpath("./w:sdt/w:sdtContent//w:p")):
        yield f"{prefix}/sdt/p{i}", Paragraph(p, container)
    for t, table in enumerate(container.tables):
        seen = set()
        for r, row in enumerate(table.rows):
            for c, cell in enumerate(row.cells):
                if cell._tc in seen:  # объединённые ячейки встречаются повторно
                    continue
                seen.add(cell._tc)
                yield from _walk(cell, f"{prefix}/t{t}/r{r}/c{c}")


def iter_paragraphs(doc: DocxDocument) -> Iterator[tuple[str, Paragraph]]:
    yield from _walk(doc, "body")
    for s, section in enumerate(doc.sections):
        for kind in ("header", "footer"):
            part = getattr(section, kind)
            if not part.is_linked_to_previous:
                yield from _walk(part, f"s{s}/{kind}")
    # Обращение к doc.comments без существующей связи создаёт пустую часть DOCX.
    if any(rel.reltype == RT.COMMENTS for rel in doc.part.rels.values()):
        for comment in doc.comments:
            yield from _walk(comment, f"comments/{comment.comment_id}")


def _tokens(p: Paragraph):
    for node in p._p.iter(*_TOKENS):
        if node.getparent().tag not in _RUNS:
            continue  # например, позиция табуляции в свойствах абзаца
        if next(node.iterancestors(qn("w:p"))) is not p._p:
            continue  # вложенный текстовый блок не является текстом внешнего абзаца
        if node.tag == qn("w:br") and node.get(qn("w:type")) in ("page", "column"):
            continue
        value = _SPECIAL.get(node.tag, node.text)
        if value:
            yield node, value


def extract(src: str | Path) -> dict[str, str]:
    """Непустые абзацы, включая комментарии, коды полей и удалённый текст правок."""
    result = {}
    for pid, p in iter_paragraphs(Document(str(src))):
        text = "".join(value for _, value in _tokens(p))
        if text.strip():
            result[pid] = text
    return result


def _spans(old: str, text: str):
    # Сначала фиксируем края: повторяющиеся буквы не должны сдвигать вставку в другой run.
    left = len(commonprefix([old, text]))
    tail = len(commonprefix([old[left:][::-1], text[left:][::-1]]))
    end = len(old) - tail
    yield 0, left, None
    middle = text[left:len(text) - tail]
    for op, i, j, a, b in SequenceMatcher(None, old[left:end], middle).get_opcodes():
        yield left + i, left + j, None if op == "equal" else middle[a:b]
    yield end, len(old), None


def _distribute(tokens, old: str, text: str) -> list[str]:
    """Оставляет совпадающие фрагменты в их исходных стилях и ссылках."""
    if len(tokens) == 1:
        return [text]
    offsets = list(accumulate((len(value) for _, value in tokens), initial=0))
    values = [""] * len(tokens)
    for start, stop, replacement in _spans(old, text):
        i = min(bisect_right(offsets, start) - 1, len(tokens) - 1)
        if replacement is None:
            while start < stop:
                end = min(offsets[i + 1], stop)
                values[i] += old[start:end]
                start = end
                i += 1
        elif replacement:
            # Перед разрывом или формулой дописываем в соседний текстовый узел.
            if start == stop and i and start == offsets[i] and tokens[i][0].tag != _TEXT:
                i -= 1
            values[i] += replacement
    return values


def _set_text(p: Paragraph, text: str, force: bool) -> None:
    tokens = list(_tokens(p))
    if not tokens:
        if text:
            p.add_run(text)
        return
    values = [value for _, value in tokens]
    old = "".join(values)
    if old != text:
        values = _distribute(tokens, old, text)
    elif not force:
        return

    for (node, original), value in zip(tokens, values):
        if value == original and (not force or node.tag != _TEXT):
            continue
        if node.tag in _READ_ONLY:
            raise ValueError("Нельзя изменять код поля, удалённый текст или формулу через текстовую правку")
        if node.tag == _TEXT and not any(c in value for c in "\t\n\r"):
            node.text = value
            if value != original and value.strip() != value:
                node.set(qn("xml:space"), "preserve")
            continue
        # python-docx кодирует табуляцию и переносы отдельными элементами Word.
        run = OxmlElement("w:r")
        run.text = value
        for child in list(run):
            node.addprevious(child)
        node.getparent().remove(node)


def apply_edits(src: str | Path, dst: str | Path, edits: dict[str, str], force=False) -> Path:
    """Применяет правки к тому же исходнику, что и extract. Неизвестные ID игнорируются."""
    doc = Document(str(src))
    for pid, p in iter_paragraphs(doc):
        if pid in edits:
            _set_text(p, edits[pid], force)
    doc.save(str(dst))
    return Path(dst)
