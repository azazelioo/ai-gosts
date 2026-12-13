import os
from pathlib import Path

from app.utils.paths import get_graphs_dir, get_standards_dir, get_storage_root

DEFAULT_STORAGE_ROOT = str(get_storage_root())
DEFAULT_GRAPHS_DIR = str(get_graphs_dir())
DEFAULT_STANDARDS_DIR = str(get_standards_dir())


def _safe_path(base: Path, name: str) -> str:
    if not name or any(sep in name for sep in ("/", "\\", ":", "\x00")) or ".." in name:
        raise ValueError(f"Invalid standard_id: {name!r}")
    base_resolved = base.resolve()
    target = (base_resolved / name).resolve()
    if not target.is_relative_to(base_resolved) or target == base_resolved:
        raise ValueError(f"Invalid standard_id: {name!r}")
    return str(target)


def ensure_storage_dirs() -> None:
    get_storage_root().mkdir(parents=True, exist_ok=True)
    get_graphs_dir().mkdir(parents=True, exist_ok=True)
    get_standards_dir().mkdir(parents=True, exist_ok=True)


def graph_path_for(standard_id: str) -> str:
    ensure_storage_dirs()
    _safe_path(get_graphs_dir(), standard_id)
    return _safe_path(get_graphs_dir(), f"{standard_id}.json")


def standard_dir_for(standard_id: str) -> str:
    ensure_storage_dirs()
    path = _safe_path(get_standards_dir(), standard_id)
    os.makedirs(path, exist_ok=True)
    return path


def standard_source_pdf_path_for(standard_id: str) -> str:
    return os.path.join(standard_dir_for(standard_id), "source.pdf")


def standard_raw_text_path_for(standard_id: str) -> str:
    return os.path.join(standard_dir_for(standard_id), "raw.txt")


def standard_cleaned_text_path_for(standard_id: str) -> str:
    return os.path.join(standard_dir_for(standard_id), "cleaned.txt")


def standard_parsed_path_for(standard_id: str) -> str:
    return os.path.join(standard_dir_for(standard_id), "parsed.json")
