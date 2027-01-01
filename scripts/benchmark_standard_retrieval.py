"""Offline CLI for manual and labelled standard retrieval. See docs/IndexRAG.md."""

import argparse
import hashlib
import json
import os
import platform
import sys
from collections import defaultdict
from dataclasses import asdict
from html import escape
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.llm.local_provider import LocalProvider
from app.schemas.standard import ParsedStandard
from app.standards.retrieval import (
    DenseRetriever,
    HybridRetriever,
    LexicalRetriever,
    Passage,
    SearchHit,
    StandardRetriever,
    passages_from_standard,
)
from app.standards.storage import _safe_path

STORAGE = ROOT / "app/storage"
ENCODERS = {
    "dense": ("DeepPavlov/rubert-base-cased", "4036cab694767a299f2b9e6492909664d9414229"),
    "mws": ("MTSAIR/RuModernBertBaseTripleMerge", "b34670b0e4d3db74bbb2e4f7607238b05669821e"),
    "mws-small": ("MTSAIR/RuModernBertSmall", "d3a019b2d1dab84c71763c9eb1bd29635bd0ee37"),
}
MODEL_FILES = ["*.json", "vocab.txt", "model.safetensors", "pytorch_model.bin"]
METHODS = ("lexical", *ENCODERS, "hybrid", "aku", "indexrag")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ExpectedRule(BaseModel, strict=True):
    target: Text
    property: Text
    operator: Text
    value: Text | int | float | bool | list[Text | int | float]
    unit: Text | None
    modality: Literal["allowed", "recommended", "required"]
    condition: Text | None
    exception: Text | None


class Question(BaseModel, strict=True):
    id: Text
    split: Literal["dev", "test"]
    tags: list[Text]
    query: Text
    status: Literal["verified", "draft"]
    pdf_pages: list[int]
    answerable: bool
    evidence_sets: list[list[Text]]
    expected_rules: list[ExpectedRule]


class UnavailableSource(BaseModel):
    number: Text
    reason: Text


class Dataset(BaseModel, strict=True):
    version: Text
    standard_id: Text
    parsed_sha256: Text
    unavailable_sources: dict[Text, UnavailableSource] = Field(default_factory=dict)
    questions: list[Question] = Field(min_length=1)


def load_text(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    return text, hashlib.sha256(text.encode()).hexdigest()


def load_questions(path: Path, standard_id: str, parsed_sha256: str, ids: set[str]) -> tuple[dict, list[dict]]:
    text, digest = load_text(path)
    data = Dataset.model_validate_json(text)
    if (data.standard_id, data.parsed_sha256) != (standard_id, parsed_sha256):
        raise ValueError(f"{path}: standard_id or parsed_sha256 does not match the corpus")
    if ids.intersection(data.unavailable_sources):
        raise ValueError("An unavailable source is present in the corpus")

    seen = set()
    rows = []
    for q in data.questions:
        if q.id in seen:
            raise ValueError(f"Duplicate question ID: {q.id}")
        seen.add(q.id)
        if q.answerable != bool(q.evidence_sets) or q.answerable != bool(q.expected_rules):
            raise ValueError(f"{q.id}: inconsistent answerable, evidence_sets and expected_rules")
        for group in q.evidence_sets:
            if not group or len(set(group)) != len(group):
                raise ValueError(f"{q.id}: empty evidence set or repeated ID")
            unknown = set(group).difference(ids, data.unavailable_sources)
            if unknown:
                raise ValueError(f"{q.id}: unknown source IDs: {sorted(unknown)}")
        if q.status == "draft":
            evaluation = "draft"
        elif not q.answerable:
            evaluation = "unanswerable"
        elif not any(ids.issuperset(group) for group in q.evidence_sets):
            evaluation = "corpus_gap"
        else:
            evaluation = "scored"
        rows.append({**q.model_dump(), "evaluation": evaluation, "results": {}})
    return {**data.model_dump(exclude={"questions"}), "sha256": digest}, rows


class BertEncoder:
    """Inject local weights into LocalProvider so it cannot download or fall back to hash."""

    def __init__(self, model: str, revision: str):
        os.environ["HF_HUB_OFFLINE"] = "1"
        from huggingface_hub import snapshot_download
        from transformers import AutoModel, AutoTokenizer

        path = snapshot_download(model, revision=revision, allow_patterns=MODEL_FILES, local_files_only=True)
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModel.from_pretrained(path, local_files_only=True).to("cpu").eval()

    def encode(self, text: str, normalize_embeddings: bool):
        import torch

        # Keep the tail of long clauses (e.g. 6.10.1); pool all windows into one vector.
        inputs = self.tokenizer(
            text,
            return_tensors="pt",
            truncation=True,
            max_length=self.model.config.max_position_embeddings,
            return_overflowing_tokens=True,
            padding=True,
        )
        inputs.pop("overflow_to_sample_mapping")
        with torch.inference_mode():
            states = self.model(**inputs).last_hidden_state
            vector = states[inputs.attention_mask.bool()].mean(0)
            return torch.nn.functional.normalize(vector, dim=0) if normalize_embeddings else vector


def prepare(method: str, passages: list[Passage], generated=None) -> tuple[StandardRetriever, str]:
    if method == "lexical":
        return LexicalRetriever(passages), f"exact number + BM25 (k1={LexicalRetriever.k1}, b={LexicalRetriever.b})"
    model, revision = ENCODERS["dense" if method in ("hybrid", "aku", "indexrag") else method]
    try:
        encoder = BertEncoder(model, revision)
    except Exception as exc:
        raise RuntimeError(
            f"{method}: нужна локальная модель {model}@{revision}, torch и transformers (extra ml). "
            f"Без модели запустите --methods lexical. {exc}"
        ) from exc
    provider = LocalProvider(model_name=model, device="cpu", encoder=encoder)
    algorithm = f"LocalProvider: {model}@{revision}, mean pooling + cosine"
    if method == "hybrid":
        return HybridRetriever(passages, provider), f"RRF (k=60): lexical + {algorithm}"
    if method in ("aku", "indexrag"):
        from scripts.indexrag_benchmark import AuthorRetriever

        return AuthorRetriever(generated, method, provider), f"IndexRAG upstream, FAISS L2, normalized vectors; {algorithm}"
    return DenseRetriever(passages, provider), algorithm


def evaluate(hits: list[SearchHit], evidence_sets: list[list[str]]) -> dict:
    found = {source for hit in hits for source in hit.source_ids}
    missing = [[source for source in group if source not in found] for group in evidence_sets]
    recall = max((len(group) - len(miss)) / len(group) for group, miss in zip(evidence_sets, missing, strict=True))
    return {"complete": [] in missing, "recall": recall, "missing_by_set": missing}


def run_method(method: str, passages: list[Passage], rows: list[dict], top_k: int, generated=None) -> dict:
    start = perf_counter()
    retriever, algorithm = prepare(method, passages, generated)
    prepare_ms = (perf_counter() - start) * 1000
    if method in ("aku", "indexrag"):
        prepare_ms += generated.stats["aku_ms"]
        if method == "indexrag":
            prepare_ms += generated.stats["bridge_ms"]
    times = []
    for row in rows:
        start = perf_counter()
        hits = retriever.search(row["query"], top_k=top_k)
        times.append((perf_counter() - start) * 1000)
        result = {"search_ms": times[-1], "hits": [asdict(hit) for hit in hits]}
        if row.get("evaluation") == "scored":
            result.update(evaluate(hits, row["evidence_sets"]))
        row["results"][method] = result
    return {"algorithm": algorithm, "prepare_ms": prepare_ms, "median_search_ms": median(times)}


def summarize(rows: list[dict], methods: dict) -> dict:
    groups = defaultdict(list)
    groups["all"] = rows
    for row in rows:
        groups["split:" + row["split"]].append(row)
        for tag in dict.fromkeys(row["tags"]):
            groups["tag:" + tag].append(row)
    summary = {}
    for name, group in groups.items():
        scored = [q for q in group if q["evaluation"] == "scored"]
        gaps = [q["id"] for q in group if q["evaluation"] == "corpus_gap"]
        metrics = {}
        if scored:
            for method in methods:
                results = [q["results"][method] for q in scored]
                count = sum(r["complete"] for r in results)
                metrics[method] = {
                    "complete_count": count,
                    "complete_at_k": count / len(scored),
                    "recall_at_k": mean(r["recall"] for r in results),
                }
        summary[name] = {
            "answerable": len(scored) + len(gaps),
            "covered": len(scored),
            "corpus_gaps": gaps,
            "metrics": metrics,
        }
    return summary


def markdown(report: dict) -> str:
    k = report["top_k"]
    lines = [
        f"# {report['standard_id']} · top_k={k} · {report['corpus_size']} пунктов",
        f"\nparsed.json SHA-256: `{report['parsed_sha256']}`",
        f"\n{report['device']}. Кэш: {report['cache']}. RAM не измерялась.",
        "\nТексты восстановлены из parsed.json, это не дословные цитаты PDF.",
    ]
    if "generation" in report:
        generation = report["generation"]
        lines.append(
            f"\nIndexRAG `{generation['upstream']}`, Ollama `{escape(generation['model'])}`. "
            f"AKU: {generation['akus']}, пунктов без AKU: {len(generation['empty_sources'])}. "
            "Время общей генерации AKU включено в подготовку каждого метода на AKU."
        )
        if "bridges" in generation:
            lines.append(
                f"\nСвязующих фактов: {generation['bridges']}. Для каждого учитываются все пункты, "
                "переданные генератору для сущности, а не доказанные источники конкретного факта. "
                "Это может завышать Complete и Recall."
            )
    for name, stats in report["methods"].items():
        line = f"\n**{name}** — {stats['algorithm']}."
        if "dataset" not in report:
            line += f" Подготовка {stats['prepare_ms']:.3f} мс; медиана поиска {stats['median_search_ms']:.3f} мс."
        lines.append(line)
    if "dataset" in report:
        data = report["dataset"]
        lines.extend(
            [
                f"\nРазметка {data['version']}, SHA-256: `{data['sha256']}`",
                "\nПокрытие = доступные / проверенные отвечаемые. Метрики — только по доступным. «—» = нет оценки.",
                "\n## Сравнение методов",
                f"\nМетод | Покрытие | Complete@{k} | Recall@{k} | Подготовка, мс | Медиана поиска, мс",
                "---|---|---|---|---|---",
            ]
        )
        overall = report["summary"]["all"]
        n = overall["covered"]
        coverage = f"{n}/{overall['answerable']}" if overall["answerable"] else "—"
        for name, timings in report["methods"].items():
            metrics = overall["metrics"].get(name)
            quality = f"{metrics['complete_count']}/{n} | {metrics['recall_at_k']:.1%}" if metrics else "— | —"
            lines.append(
                f"{name} | {coverage} | {quality} | {timings['prepare_ms']:.3f} | {timings['median_search_ms']:.3f}"
            )

        lines.extend([
            "\n### По выборкам и тегам",
            f"\nГруппа | Покрытие | Метод | Complete@{k} | Recall@{k}",
            "---|---|---|---|---",
        ])
        for group, stats in report["summary"].items():
            if group == "all":
                continue
            n = stats["covered"]
            coverage = f"{n}/{stats['answerable']}" if stats["answerable"] else "—"
            if not n:
                lines.append(f"{group} | {coverage} | — | — | —")
            for name, metrics in stats["metrics"].items():
                lines.append(
                    f"{group} | {coverage} | {name} | {metrics['complete_count']}/{n} | {metrics['recall_at_k']:.1%}"
                )

        differences = []
        for row in report["queries"]:
            complete = [name for name, result in row["results"].items() if result.get("complete")]
            if complete and len(complete) < len(report["methods"]):
                differences.append(f"- {row['id']}: полный набор только у {', '.join(complete)}")
        if differences:
            lines.extend([f"\n### Где методы разошлись по Complete@{k}\n", *differences])

    def labels(ids):
        return ", ".join(f"{report['sources'][i]['number']} (`{i}`)" for i in ids) or "—"

    for row in report["queries"]:
        lines.append(f"\n## {row['id']}: {escape(row['query'])}")
        sources = {}
        if "evaluation" in row:
            lines.append(f"\n{row['split']} · {row['evaluation']} · PDF: {row['pdf_pages']}")
            for group in row["evidence_sets"]:
                lines.append(f"\nПолный набор: {labels(group)}")
                sources.update(dict.fromkeys(group))
        for method, result in row["results"].items():
            lines.append(f"\n### {method} · {result['search_ms']:.3f} мс\n")
            if "complete" in result:
                missing = " / ".join(map(labels, result["missing_by_set"]))
                lines.append(
                    f"Complete: {int(result['complete'])}, Recall: {result['recall']:.3f}. Пропуски по наборам: {missing}\n"
                )
            if not result["hits"]:
                lines.append("Нет совпадений.")
            for rank, hit in enumerate(result["hits"], 1):
                sources.update(dict.fromkeys(hit["source_ids"]))
                lines.append(f"{rank}. {labels(hit['source_ids'])}")
                if hit["kind"] != "passage":
                    lines.append(f"   {hit['kind']} (генерация): {escape(hit['text'])}")
        if sources:
            lines.append("\n### Источники")
        for source in sources:
            item = report["sources"][source]
            text = item["text"] if "text" in item else "Недоступен: " + item["reason"]
            lines.append(f"\n**{labels([source])}** — {escape(text, quote=False)}")
    return "\n".join(lines) + "\n"


def benchmark(args: argparse.Namespace) -> dict:
    folder = Path(_safe_path(STORAGE / "standards", args.standard_id))
    raw, digest = load_text(folder / "parsed.json")
    passages = passages_from_standard(ParsedStandard.model_validate_json(raw))
    sources = {p.id: {"number": p.number, "text": p.text} for p in passages}
    report = {
        "standard_id": args.standard_id,
        "parsed_sha256": digest,
        "corpus_size": len(passages),
        "top_k": args.top_k,
        "device": f"CPU, {platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "cache": "индекс заново в памяти, без прогрева; кэш ОС не сбрасывался",
    }
    if set(args.methods) - {"lexical"}:
        report["cache"] += "; веса энкодеров из локального кэша Hugging Face"
    if args.query is not None:
        rows = [{"id": "manual", "query": args.query, "results": {}}]
    else:
        path = args.dataset or ROOT / "benchmarks/standard_retrieval" / f"{args.standard_id}.json"
        data, rows = load_questions(path, args.standard_id, digest, set(sources))
        report["dataset"] = data
        sources.update(data["unavailable_sources"])
    generated = None
    if {"aku", "indexrag"}.intersection(args.methods):
        from scripts.indexrag_benchmark import generate

        generated = generate(passages, args.indexrag_model, bridges="indexrag" in args.methods)
        report["generation"] = generated.stats
    report["methods"] = {name: run_method(name, passages, rows, args.top_k, generated) for name in args.methods}
    report["queries"] = rows
    if args.query is None:
        report["summary"] = summarize(rows, report["methods"])
    used = {i for q in rows for group in q.get("evidence_sets", []) for i in group}
    used.update(
        i for q in rows for result in q["results"].values() for hit in result["hits"] for i in hit["source_ids"]
    )
    report["sources"] = {i: sources[i] for i in sorted(used)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--standard-id", required=True)
    parser.add_argument("--methods", default="lexical", help=",".join(METHODS))
    parser.add_argument("--indexrag-model", help="local Ollama chat model for aku/indexrag")
    parser.add_argument("--top-k", type=int, default=5)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--query")
    mode.add_argument("--dataset", type=Path, help="default: benchmarks/standard_retrieval/<standard-id>.json")
    parser.add_argument("--out", type=Path, default=ROOT / "test-results/retrieval")
    args = parser.parse_args()
    args.methods = [name.strip() for name in args.methods.split(",")]
    if set(args.methods).difference(METHODS) or len(set(args.methods)) != len(args.methods):
        parser.error(f"--methods: choose each method once from {','.join(METHODS)}")
    if {"aku", "indexrag"}.intersection(args.methods) and not (args.indexrag_model or "").strip():
        parser.error("aku/indexrag require --indexrag-model (local Ollama)")
    if args.top_k < 1 or (args.query is not None and not args.query.strip()):
        parser.error("--top-k must be positive and --query must not be blank")
    out = args.out.resolve()
    if out.is_relative_to(STORAGE.resolve()) or out.is_relative_to(ROOT / "tests"):
        parser.error("--out must be outside app/storage and tests")
    if args.dataset and args.dataset.resolve() in (out / "results.json", out / "report.md"):
        parser.error("--out would overwrite --dataset")
    try:
        report = benchmark(args)
        files = {"report.md": markdown(report), "results.json": json.dumps(report, ensure_ascii=False, indent=2) + "\n"}
        out.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            path = out / name
            if path.is_symlink():
                parser.error(f"Refusing to overwrite symlink: {path}")
            path.write_text(text, encoding="utf-8")
            print(path)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
