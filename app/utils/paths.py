import os
import shutil
import sys
from pathlib import Path

APP_NAME = "DocumentFormatter"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path.cwd()


def get_exe_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def get_templates_dir() -> Path:
    if is_frozen():
        return get_bundle_dir() / "templates"
    return Path("templates")


def get_data_dir() -> Path:
    override = os.getenv("APP_DATA_DIR", "").strip()
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.getenv("LOCALAPPDATA", "").strip()
        if base:
            return Path(base) / APP_NAME
        return Path.home() / "AppData" / "Local" / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.getenv("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def get_storage_root() -> Path:
    if os.getenv("APP_DATA_DIR", "").strip() or is_frozen():
        return get_data_dir() / "storage"
    return Path("app") / "storage"


def get_graphs_dir() -> Path:
    return get_storage_root() / "graphs"


def get_standards_dir() -> Path:
    return get_storage_root() / "standards"


def get_chroma_dir() -> Path:
    return get_storage_root() / "chroma"


def get_cache_dir() -> Path:
    return get_data_dir() / "cache"


def seed_bundled_storage() -> None:
    bundled = get_bundle_dir() / "bundled_storage"
    if not bundled.is_dir():
        return

    target_root = get_storage_root()
    for src in bundled.rglob("*"):
        if not src.is_file():
            continue
        dst = target_root / src.relative_to(bundled)
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
