import json

import pytest

from app.standards.retrieval import HybridRetriever, Passage
from scripts import benchmark_standard_retrieval as bench
from scripts.indexrag_benchmark import AuthorRetriever, generate


class Embeddings:
    def embed(self, text):
        return [1.0, 0.0] if text in ("шрифт", "общий") else [0.0, 1.0]


def test_rrf_merges_the_same_source_once():
    passages = [Passage("a", "1", "общий"), Passage("b", "2", "шрифт"), Passage("c", "3", "таблица")]
    hits = HybridRetriever(passages, Embeddings()).search("шрифт", top_k=2)
    assert [hit.source_ids for hit in hits] == [("b",), ("a",)]


@pytest.mark.parametrize("method", ["mws", "mws-small"])
def test_mws_uses_its_own_snapshot(monkeypatch, method):
    def check_snapshot(model, revision):
        assert (model, revision) == bench.ENCODERS[method]
        raise OSError("missing snapshot")

    monkeypatch.setattr(bench, "BertEncoder", check_snapshot)
    with pytest.raises(RuntimeError, match=f"{method}: .*missing snapshot"):
        bench.prepare(method, [])


def test_author_indexrag_with_local_http_fixture(monkeypatch):
    pytest.importorskip("indexrag")
    import httpx

    calls = []

    def respond(self, request, **kwargs):
        assert str(request.url) == "http://127.0.0.1:11434/v1/chat/completions"
        calls.append(json.loads(request.content))
        content = {"all_faqs": [{"question": "What?", "answer": "текст", "entities": ["font"]}]}
        if len(calls) == 5:
            content = ["общий"]
        message = {"role": "assistant", "content": json.dumps(content)}
        return httpx.Response(200, request=request, json={"choices": [{"index": 0, "message": message}]})

    monkeypatch.setattr(httpx.Client, "send", respond)
    passages = [Passage(f"p{i}", str(i), "текст") for i in range(4)]
    generated = generate(passages, "fixture", bridges=True)
    aku = AuthorRetriever(generated, "aku", Embeddings())
    full = AuthorRetriever(generated, "indexrag", Embeddings())
    assert len(calls) == 5
    assert {h.kind for h in aku.search("шрифт", top_k=5)} == {"aku"}
    (hit,) = full.search("шрифт", top_k=1)
    assert hit.kind == "bridge" and hit.source_ids == ("p0", "p1", "p2", "p3")
