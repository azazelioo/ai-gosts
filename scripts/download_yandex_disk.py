"""Download a public Yandex Disk folder without overwriting local files."""

import os
from pathlib import Path
import re
import sys
import tempfile

from dotenv import load_dotenv
import requests

ROOT = Path(__file__).resolve().parents[1]
API = "https://cloud-api.yandex.net/v1/disk/public/resources"
DEFAULT_DEST = Path("tests/fixtures/parsing")
LEGACY_DEST = Path("tests/qa_ace/fixtures")


def main():
    load_dotenv(ROOT / ".env")
    public_key = os.getenv("YANDEX_DISK_PUBLIC_URL", "").strip()
    if not public_key:
        raise SystemExit("Укажите публичную ссылку в YANDEX_DISK_PUBLIC_URL в .env")
    destination = Path(os.getenv("YANDEX_DISK_DEST") or DEFAULT_DEST)
    destination = (ROOT / destination).resolve()
    if destination == ROOT / LEGACY_DEST:
        destination = ROOT / DEFAULT_DEST
    destination.mkdir(parents=True, exist_ok=True)

    fixture_paths = {}
    scenario_dirs = {}
    if destination == ROOT / DEFAULT_DEST:
        # Also support a public fixture folder using the former flat layout.
        from tests.support.parser.catalog import SCENARIO_DIRS, catalogued_fixtures, fixture_path

        scenario_dirs = SCENARIO_DIRS
        for case in catalogued_fixtures():
            path = fixture_path(*case)
            fixture_paths[path.name] = path.relative_to(destination)

    def metadata(path, offset=0):
        response = requests.get(API, params={
            "public_key": public_key, "path": path, "limit": 100, "offset": offset,
        }, timeout=60)
        response.raise_for_status()
        return response.json()

    def download(remote_path, target):
        relative = target.relative_to(destination)
        if relative.parts[0] not in scenario_dirs.values():
            fixture = fixture_paths.get(target.name)
            if fixture is not None:
                target = destination / fixture
            elif scenario_dirs and (match := re.fullmatch(r"case_(\d+)_.*\.docx", target.name)):
                folder = scenario_dirs.get(int(match[1]))
                if folder is not None:
                    target = destination / folder / target.name
        if target.exists():
            print(f"Пропущен существующий файл: {target}")
            return
        response = requests.get(API + "/download", params={
            "public_key": public_key, "path": remote_path,
        }, timeout=60)
        response.raise_for_status()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with requests.get(response.json()["href"], stream=True, timeout=(30, 300)) as data:
                data.raise_for_status()
                with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
                    temporary = Path(out.name)
                    for chunk in data.iter_content(1024 * 1024):
                        out.write(chunk)
            try:
                os.link(temporary, target)
                print(f"Скачан: {target}")
            except FileExistsError:
                print(f"Пропущен существующий файл: {target}")
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def walk(path, target):
        first = metadata(path)
        if first["type"] == "file":
            download(path, target)
            return
        offset = 0
        page = first
        while True:
            embedded = page["_embedded"]
            items = embedded["items"]
            for item in items:
                name = item["name"]
                if name in ("", ".", "..") or "/" in name or "\\" in name:
                    raise ValueError(f"Недопустимое имя файла: {name!r}")
                walk(item["path"], target / name)
            offset += len(items)
            if not items or offset >= embedded["total"]:
                break
            page = metadata(path, offset)

    root = metadata("/")
    if root["type"] == "file":
        name = root["name"]
        if name in ("", ".", "..") or "/" in name or "\\" in name:
            raise ValueError(f"Недопустимое имя файла: {name!r}")
        download("/", destination / name)
    else:
        walk("/", destination)


if __name__ == "__main__":
    # Direct `python scripts/...` execution puts only scripts/ on the import path.
    sys.path.insert(0, str(ROOT))
    main()
