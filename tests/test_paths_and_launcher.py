import socket
from unittest.mock import Mock

import pytest

import launcher
from app.agents.rag_agent.service import GraphRAGService
from app.llm.base import EmbeddingProvider, LLMProvider
from app.standards import storage
from app.standards.registry import StandardRegistry
from app.utils import paths


def test_default_paths_in_dev_mode(monkeypatch):
    monkeypatch.delenv("APP_DATA_DIR", raising=False)
    monkeypatch.setattr(paths, "is_frozen", lambda: False)

    assert paths.get_templates_dir() == paths.Path("templates")
    assert paths.get_storage_root() == paths.Path("app") / "storage"
    assert paths.get_chroma_dir() == paths.Path("app") / "storage" / "chroma"


def test_paths_override_via_app_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(paths, "is_frozen", lambda: False)

    assert paths.get_storage_root() == tmp_path / "storage"
    assert paths.get_graphs_dir() == tmp_path / "storage" / "graphs"
    assert paths.get_standards_dir() == tmp_path / "storage" / "standards"
    assert paths.get_chroma_dir() == tmp_path / "storage" / "chroma"


def test_rag_service_uses_dynamic_chroma_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    service = GraphRAGService(
        llm_provider=Mock(spec_set=LLMProvider),
        embedding_provider=Mock(spec_set=EmbeddingProvider),
        registry=StandardRegistry(),
    )
    assert service._persist_directory == str(tmp_path / "storage" / "chroma")


@pytest.mark.parametrize("bad_id", ["", ".", "../escape", r"..\escape", "a/b", "C:evil", ".."])
def test_storage_rejects_path_traversal(monkeypatch, tmp_path, bad_id):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError):
        storage.graph_path_for(bad_id)
    with pytest.raises(ValueError):
        storage.standard_dir_for(bad_id)


def test_seed_bundled_storage_does_not_overwrite_existing(monkeypatch, tmp_path):
    bundle_dir = tmp_path / "bundle"
    seed_file = bundle_dir / "bundled_storage" / "graphs" / "gost_7_32_2017.json"
    seed_file.parent.mkdir(parents=True)
    seed_file.write_text('{"version": "bundled"}', encoding="utf-8")

    data_dir = tmp_path / "userdata"
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    monkeypatch.setattr(paths, "get_bundle_dir", lambda: bundle_dir)

    paths.seed_bundled_storage()
    dst = data_dir / "storage" / "graphs" / "gost_7_32_2017.json"
    assert dst.read_text(encoding="utf-8") == '{"version": "bundled"}'

    dst.write_text('{"version": "modified"}', encoding="utf-8")
    paths.seed_bundled_storage()
    assert dst.read_text(encoding="utf-8") == '{"version": "modified"}'


def test_load_env_file_respects_existing_env(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\nMISTRAL_API_KEY="secret-from-file"\nCHAT_MODE=local\n',
        encoding="utf-8-sig",
    )
    monkeypatch.setenv("CHAT_MODE", "api")
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)

    launcher.load_env_file(env_file)

    assert launcher.os.environ["MISTRAL_API_KEY"] == "secret-from-file"
    assert launcher.os.environ["CHAT_MODE"] == "api"


def test_find_free_port_skips_occupied_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        busy_port = occupied.getsockname()[1]

        chosen = launcher.find_free_port("127.0.0.1", busy_port, max_attempts=10)
        assert chosen != busy_port
