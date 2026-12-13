from scripts import download_yandex_disk as downloader


class Response:
    def __init__(self, value=None, content=b""):
        self.value = value
        self.content = content

    def raise_for_status(self):
        pass

    def json(self):
        return self.value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, size):
        yield self.content


def test_download_public_folder_preserves_existing_files(tmp_path, monkeypatch):
    monkeypatch.setenv("YANDEX_DISK_PUBLIC_URL", "https://disk.yandex.ru/d/example")
    monkeypatch.setenv("YANDEX_DISK_DEST", str(tmp_path))
    (tmp_path / "existing.docx").write_bytes(b"original")
    calls = []

    def get(url, params=None, **kwargs):
        calls.append((url, params))
        if url == downloader.API and params["path"] == "/":
            return Response({"type": "dir", "_embedded": {
                "items": [
                    {"name": "existing.docx", "path": "/existing.docx"},
                    {"name": "new.docx", "path": "/new.docx"},
                ], "total": 2,
            }})
        if url == downloader.API:
            return Response({"type": "file"})
        if url == downloader.API + "/download":
            return Response({"href": "https://example.test/download"})
        return Response(content=b"new")

    monkeypatch.setattr(downloader.requests, "get", get)
    downloader.main()
    assert (tmp_path / "existing.docx").read_bytes() == b"original"
    assert (tmp_path / "new.docx").read_bytes() == b"new"
    assert sum(url == downloader.API + "/download" for url, _ in calls) == 1


def test_default_destination_accepts_flat_fixture_links(tmp_path, monkeypatch):
    from tests.support.parser import catalog

    fixture_root = tmp_path / downloader.DEFAULT_DEST
    monkeypatch.setattr(downloader, "ROOT", tmp_path)
    monkeypatch.setattr(catalog, "FIXTURES_ROOT", fixture_root)
    monkeypatch.setenv("YANDEX_DISK_PUBLIC_URL", "https://disk.yandex.ru/d/example")
    monkeypatch.setenv("YANDEX_DISK_DEST", str(downloader.LEGACY_DEST))

    def get(url, **kwargs):
        if url == downloader.API:
            return Response({"type": "file", "name": "41-base.docx"})
        if url == downloader.API + "/download":
            return Response({"href": "https://example.test/download"})
        return Response(content=b"fixture")

    monkeypatch.setattr(downloader.requests, "get", get)
    downloader.main()
    assert catalog.fixture_path(41).read_bytes() == b"fixture"
    assert not (tmp_path / downloader.LEGACY_DEST).exists()
