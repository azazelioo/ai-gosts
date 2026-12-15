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
                    {"name": "existing.docx", "path": "/existing.docx", "type": "file"},
                    {"name": "new.docx", "path": "/new.docx", "type": "file"},
                ], "total": 2,
            }})
        if url == downloader.API + "/download":
            return Response({"href": "https://example.test/download"})
        return Response(content=b"new")

    monkeypatch.setattr(downloader.requests, "get", get)
    downloader.main()
    assert (tmp_path / "existing.docx").read_bytes() == b"original"
    assert (tmp_path / "new.docx").read_bytes() == b"new"
    assert sum(url == downloader.API + "/download" for url, _ in calls) == 1


def test_download_default_fixture_tree(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "ROOT", tmp_path)
    monkeypatch.delenv("YANDEX_DISK_PUBLIC_URL", raising=False)
    monkeypatch.delenv("YANDEX_DISK_DEST", raising=False)

    def get(url, params=None, **kwargs):
        if url == downloader.API:
            assert params["public_key"] == downloader.DEFAULT_PUBLIC_URL
            item = {
                "/fixtures": {"name": "documents", "path": "/fixtures/documents", "type": "dir"},
                "/fixtures/documents": {
                    "name": "demo.json", "path": "/fixtures/documents/demo.json", "type": "file",
                },
            }[params["path"]]
            return Response({"type": "dir", "_embedded": {"items": [item], "total": 1}})
        if url == downloader.API + "/download":
            assert params["path"] == "/fixtures/documents/demo.json"
            return Response({"href": "https://example.test/download"})
        return Response(content=b"fixture")

    monkeypatch.setattr(downloader.requests, "get", get)
    downloader.main()
    assert (tmp_path / "tests/fixtures/documents/demo.json").read_bytes() == b"fixture"
