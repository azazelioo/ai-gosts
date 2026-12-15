"""Download fixtures from public Yandex Disk without overwriting local files."""

import os
from pathlib import Path
import tempfile

from dotenv import load_dotenv
import requests

ROOT = Path(__file__).resolve().parents[1]
API = "https://cloud-api.yandex.net/v1/disk/public/resources"
DEFAULT_PUBLIC_URL = "https://disk.360.yandex.ru/d/Vogwp3IzNqtxyA"
DEFAULT_DEST = Path("tests/fixtures")


def download_fixtures(public_url: str, destination: Path, source: str = "/") -> None:
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)

    def metadata(path, offset=0):
        response = requests.get(API, params={
            "public_key": public_url, "path": path, "limit": 100, "offset": offset,
        }, timeout=60)
        response.raise_for_status()
        return response.json()

    def download(remote_path, target):
        if not target.resolve().is_relative_to(destination):
            raise ValueError(f"Путь выходит за пределы папки назначения: {target}")
        if target.exists():
            print(f"Пропущен существующий файл: {target}")
            return
        response = requests.get(API + "/download", params={
            "public_key": public_url, "path": remote_path,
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

    def checked_name(item):
        name = item["name"]
        if name in ("", ".", "..") or Path(name).name != name or "\\" in name:
            raise ValueError(f"Недопустимое имя файла: {name!r}")
        return name

    def walk(path, target):
        offset = 0
        while True:
            page = metadata(path, offset)
            if page["type"] == "file":
                download(path, target / checked_name(page))
                return
            embedded = page["_embedded"]
            items = embedded["items"]
            for item in items:
                child = target / checked_name(item)
                if item["type"] == "dir":
                    walk(item["path"], child)
                else:
                    download(item["path"], child)
            offset += len(items)
            if not items or offset >= embedded["total"]:
                return

    walk(source, destination)


def main() -> None:
    load_dotenv(ROOT / ".env")
    public_url = os.getenv("YANDEX_DISK_PUBLIC_URL", "").strip() or DEFAULT_PUBLIC_URL
    destination = ROOT / (os.getenv("YANDEX_DISK_DEST") or DEFAULT_DEST)
    source = "/fixtures" if public_url == DEFAULT_PUBLIC_URL else "/"
    download_fixtures(public_url, destination, source)


if __name__ == "__main__":
    main()
