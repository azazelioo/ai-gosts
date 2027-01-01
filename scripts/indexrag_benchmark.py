"""Adapter for Bao & Shi's IndexRAG checkout, not app.agents.rag_agent."""

import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from app.llm.base import EmbeddingProvider
from app.standards.retrieval import Passage, SearchHit

UPSTREAM = "6d05d4c75fa03f5a6bbd162d1963b0deaa9d9873"


@dataclass
class Generated:
    faqs: list[dict]
    bridges: list[dict]
    stats: dict


def generate(passages: list[Passage], model: str, *, bridges: bool) -> Generated:
    import httpx
    import indexrag
    import openai
    from indexrag.aku.extractor import extract_akus_from_chunk
    from indexrag.bridging_facts.generator import generate_all_bridging_facts

    checkout = Path(indexrag.__file__).resolve().parent
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True, text=True).stdout.strip()
    if revision != UPSTREAM:
        raise RuntimeError(f"Install the IndexRAG checkout at {UPSTREAM} in editable mode (docs/IndexRAG.md)")

    # Upstream constructs openai.OpenAI() internally; never inherit a cloud URL or key.
    with (
        openai.OpenAI(
            base_url="http://127.0.0.1:11434/v1",
            api_key="local",
            max_retries=0,
            http_client=httpx.Client(trust_env=False, follow_redirects=False, timeout=600),
        ) as client,
        patch.object(openai, "OpenAI", return_value=client),
    ):
        start = perf_counter()
        faqs = []
        for p in passages:
            result = extract_akus_from_chunk(p.text, chunk_id=p.id, source=p.id, model=model)
            if result.error:
                raise RuntimeError(f"IndexRAG AKU {p.id} (local Ollama): {result.error}")
            faqs.append({"chunk_metadata": {"source": p.id}, "faqs": result.to_faq_dicts()})
        stats = {
            "upstream": revision,
            "model": model,
            "aku_ms": (perf_counter() - start) * 1000,
            "akus": sum(len(row["faqs"]) for row in faqs),
            "empty_sources": [row["chunk_metadata"]["source"] for row in faqs if not row["faqs"]],
        }
        if not stats["akus"]:
            raise RuntimeError("IndexRAG: no AKUs generated")
        records = []
        if bridges:
            start = perf_counter()
            output = generate_all_bridging_facts(faqs, model=model, concurrency=1)
            counts = output["stats"]
            if (
                counts["errors"]
                or counts["completed_entities"] != counts["total_entities"]
                or not counts["total_bridging_facts"]
            ):
                raise RuntimeError(f"IndexRAG: incomplete or empty bridging step: {counts}")
            stats.update(bridge_ms=(perf_counter() - start) * 1000, bridges=counts["total_bridging_facts"])
            records = output["bridging_facts"]
    return Generated(faqs, records, stats)


class AuthorRetriever:
    def __init__(self, generated: Generated, method: str, provider: EmbeddingProvider):
        from indexrag.indexing import indexrag_store
        from indexrag.retrieval import semantic_search
        from langchain_core.embeddings import Embeddings

        class LocalEmbeddings(Embeddings):
            def embed_documents(self, texts):
                return [provider.embed(text) for text in texts]

            def embed_query(self, text):
                return provider.embed(text)

        records = generated.bridges if method == "indexrag" else []
        # Upstream's bridge label truncates sources to three; the generator retains all of them.
        self.sources = {item["entity"]: tuple(item["sources"]) for item in records}
        embeddings = LocalEmbeddings()
        with (
            TemporaryDirectory() as tmp,
            patch.object(indexrag_store, "OpenAIEmbeddings", return_value=embeddings),
            patch.object(semantic_search, "OpenAIEmbeddings", return_value=embeddings),
        ):
            path = Path(tmp) / "index"
            if not indexrag_store.build_indexrag_store(path, generated.faqs, records):
                raise RuntimeError("IndexRAG: FAISS build failed")
            self.searcher = semantic_search.SemanticSearch(enable_bm25=False)
            self.searcher.load_vector_store(str(path))  # Only the private index just built above.

    def search(self, query: str, *, top_k: int) -> list[SearchHit]:
        hits = []
        for doc, _ in self.searcher.search(query, top_k=top_k):
            if doc.metadata["type"] == "bridging_fact":
                hits.append(SearchHit(doc.page_content, self.sources[doc.metadata["entity"]], "bridge"))
            else:
                hits.append(SearchHit(doc.page_content, (doc.metadata["source"],), "aku"))
        return hits
