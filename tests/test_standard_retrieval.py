import json
import sys

import pytest

from app.llm.base import EmbeddingProvider
from app.schemas.standard import ParsedStandard
from app.standards.retrieval import DenseRetriever, LexicalRetriever, Passage, SearchHit, passages_from_standard
from scripts import benchmark_standard_retrieval as bench


class FakeEmbeddings(EmbeddingProvider):
    def __init__(self):
        self.calls = []

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        return [100, 100] if text == "Таблица" else [1, 0]


def test_exact_number_and_cosine_share_provenance():
    passages = [Passage("a", "6.10", "Таблица"), Passage("b", "6.1", "Рисунок")]
    provider = FakeEmbeddings()
    dense = DenseRetriever(passages, provider)
    lexical = LexicalRetriever(passages)
    query = "Таблица в п. 6.1."
    expected = [SearchHit("Рисунок", ("b",))]
    assert lexical.search(query, top_k=1) == dense.search(query, top_k=1) == expected
    assert lexical.search("6.10", top_k=2) == [SearchHit("Таблица", ("a",))]
    dense.search("Другой запрос", top_k=1)
    assert provider.calls == ["Таблица", "Рисунок", query, "Другой запрос"]


def test_evaluation_unions_sources_and_chooses_best_complete_alternative():
    hits = [SearchHit("A", ("a",))] * 2
    sets = [["x", "y", "z"], ["a", "b"]]
    assert bench.evaluate(hits, sets) == {"complete": False, "recall": 0.5, "missing_by_set": [["x", "y", "z"], ["b"]]}
    hits.append(SearchHit("derived", ("b", "c"), "bridge"))
    assert bench.evaluate(hits, sets)["complete"]
    assert bench.evaluate(hits, [["b", "c"]])["recall"] == 1


def test_gost_continuations_and_duplicate_numbers():
    standard = ParsedStandard.model_validate_json((bench.STORAGE / "standards/gost_7_32_2017/parsed.json").read_bytes())
    passages = {p.id: p for p in passages_from_standard(standard)}
    assert passages["gost_rule_8"].text.endswith("место и год составления отчета.")
    assert passages["gost_rule_65"].text.endswith("на титульном листе не проставляют.")
    assert "в центре под рисунком без точки" in passages["gost_rule_90"].text
    assert passages["gost_rule_0"].number == passages["gost_rule_70"].number == "3.1"
    assert "ВИНИТИ" not in passages["gost_rule_0"].text
    standard.rules.append(standard.rules[0])
    with pytest.raises(ValueError, match="duplicate rule ID"):
        passages_from_standard(standard)


def test_pilot_separates_coverage_and_scoring(tmp_path, monkeypatch):
    argv = ["benchmark", "--standard-id", "gost_7_32_2017", "--out", str(tmp_path), "--top-k", "1"]
    monkeypatch.setattr(sys, "argv", argv)
    bench.main()
    result = tmp_path / "results.json"
    report = json.loads(result.read_text(encoding="utf-8"))
    comparison = (tmp_path / "report.md").read_text(encoding="utf-8")
    summary = report["summary"]
    metrics = summary["all"]["metrics"]["lexical"]
    assert "Метод | Покрытие | Complete@1 | Recall@1 | Подготовка, мс | Медиана поиска, мс" in comparison
    assert f"lexical | 11/12 | {metrics['complete_count']}/11 | {metrics['recall_at_k']:.1%} |" in comparison
    assert summary["all"]["answerable"] == 12
    assert summary["all"]["covered"] == 11
    assert summary["all"]["corpus_gaps"] == ["optional-elements"]
    assert summary["tag:multi_hop"]["metrics"]["lexical"]["complete_count"] == 0
    assert not summary["tag:no_answer"]["metrics"]
    for q in report["queries"]:
        lexical = q["results"]["lexical"]
        assert len(lexical["hits"]) <= 1
        assert ("recall" in lexical) == (q["evaluation"] == "scored")

    monkeypatch.setattr(sys, "argv", argv + ["--query", "6.5.7"])
    monkeypatch.setattr(bench, "load_questions", lambda *_: pytest.fail("manual mode read the dataset"))
    bench.main()
    manual = json.loads(result.read_text(encoding="utf-8"))
    assert "summary" not in manual and "dataset" not in manual
    assert set(manual["sources"]) == {"gost_rule_90"}


def test_dataset_rejects_mismatched_corpus_and_unknown_ids():
    path = bench.ROOT / "benchmarks/standard_retrieval/gost_7_32_2017.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="parsed_sha256"):
        bench.load_questions(path, data["standard_id"], "outdated", set())
    with pytest.raises(ValueError, match="unknown source IDs"):
        bench.load_questions(path, data["standard_id"], data["parsed_sha256"], set())


def test_no_hash_fallback_on_missing_model(monkeypatch):
    def unavailable(model, revision):
        assert (model, revision) == bench.ENCODERS["dense"]
        raise OSError("missing model")

    monkeypatch.setattr(bench, "BertEncoder", unavailable)
    with pytest.raises(RuntimeError, match="dense: .*missing model"):
        bench.prepare("dense", [Passage("a", "1", "Пример")])
