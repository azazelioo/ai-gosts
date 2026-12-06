"""Public parser API.

The DOCX editing helpers do not need Docling. Heavy Docling imports are delayed
until ``parse``, ``save`` or ``load`` is called, so tools that only extract or
apply DOCX text edits can be imported in a lightweight environment.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .editor import apply_edits, extract
from .verify import check_assets

if TYPE_CHECKING:  # pragma: no cover
    from docling_core.types.doc import DoclingDocument


def parse(path: str | Path, ocr: bool = True) -> "DoclingDocument":
    from .converter import parse as _parse

    return _parse(path, ocr=ocr)


def save(doc: "DoclingDocument", source: str | Path, out_dir: str | Path) -> Path:
    from .storage import save as _save

    return _save(doc, source, out_dir)


def load(markup: str | Path) -> "DoclingDocument":
    from .storage import load as _load

    return _load(markup)


__all__ = ["parse", "save", "load", "extract", "apply_edits", "check_assets"]
