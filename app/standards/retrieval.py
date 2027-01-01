"""Read-only, in-memory retrieval over the rules of one parsed standard."""

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Literal, Protocol

from app.llm.base import EmbeddingProvider
from app.schemas.standard import ParsedStandard


@dataclass(frozen=True)
class Passage:
    id: str
    number: str
    text: str


@dataclass(frozen=True)
class SearchHit:
    text: str
    source_ids: tuple[str, ...]
    kind: Literal["passage", "aku", "bridge"] = "passage"


class StandardRetriever(Protocol):
    def search(self, query: str, *, top_k: int) -> list[SearchHit]: ...


def passages_from_standard(standard: ParsedStandard) -> list[Passage]:
    # The parser sometimes keeps only the first line in rules, but all blocks in sections.
    sections = defaultdict(list)
    for section in standard.sections:
        for block in re.split(r"\n+(?=\d+(?:\.\d+)+\s)", section.text):
            number, _, body = " ".join(block.split()).partition(" ")
            sections[section.id, number].append(body)

    passages = []
    seen = set()
    for rule in standard.rules:
        if not rule.id.strip() or rule.id in seen:
            raise ValueError(f"Empty or duplicate rule ID: {rule.id!r}")
        seen.add(rule.id)
        title, content = rule.title.strip(), rule.content.strip()
        text = content if content == title or content.startswith(title + " ") else f"{title} {content}"
        text = " ".join(text.split())
        if not text:
            raise ValueError(f"Empty passage: {rule.id}")
        candidates = sections[rule.section_id, rule.number]
        if len(candidates) == 1 and candidates[0].startswith(text):
            text = candidates[0]
        passages.append(Passage(rule.id, rule.number, text))
    if not passages:
        raise ValueError("Standard has no rules")
    return passages


def _tokens(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)+|[^\W_]+", text.casefold().replace("ё", "е"))


class LexicalRetriever:
    """Exact clause number first, then BM25 with positive IDF and unique query terms."""

    k1 = 1.2
    b = 0.75

    def __init__(self, passages: list[Passage]):
        self.passages = passages
        self.terms = [Counter(_tokens(p.text)) for p in passages]
        df = Counter(term for doc in self.terms for term in doc)
        n = len(passages)
        self.idf = {term: math.log1p((n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
        average = sum(doc.total() for doc in self.terms) / n or 1
        self.norms = [self.k1 * (1 - self.b + self.b * doc.total() / average) for doc in self.terms]

    def search(self, query: str, *, top_k: int) -> list[SearchHit]:
        terms = dict.fromkeys(_tokens(query))
        ranked = []
        for passage, counts, norm in zip(self.passages, self.terms, self.norms, strict=True):
            score = sum(self.idf[t] * counts[t] * (self.k1 + 1) / (counts[t] + norm) for t in terms if t in counts)
            exact = passage.number in terms
            if exact or score:
                ranked.append((exact, score, passage))
        ranked.sort(key=lambda row: row[:2], reverse=True)
        return [SearchHit(p.text, (p.id,)) for _, _, p in ranked[:top_k]]


class HybridRetriever:
    """Equal-weight reciprocal rank fusion over both full rankings of the same corpus."""

    def __init__(self, passages: list[Passage], provider: EmbeddingProvider):
        self.size = len(passages)
        self.lexical = LexicalRetriever(passages)
        self.dense = DenseRetriever(passages, provider)

    def search(self, query: str, *, top_k: int) -> list[SearchHit]:
        scores = defaultdict(float)
        for retriever in (self.lexical, self.dense):
            for rank, hit in enumerate(retriever.search(query, top_k=self.size), 1):
                scores[hit] += 1 / (60 + rank)
        return sorted(scores, key=scores.get, reverse=True)[:top_k]


class DenseRetriever:
    def __init__(self, passages: list[Passage], provider: EmbeddingProvider):
        self.provider = provider
        self.index = [(p, self._unit(p.text)) for p in passages]

    def _unit(self, text: str) -> list[float]:
        vector = self.provider.embed(text)
        norm = math.hypot(*vector)
        if not norm or not math.isfinite(norm):
            raise ValueError("Empty, zero or non-finite embedding")
        return [x / norm for x in vector]

    def search(self, query: str, *, top_k: int) -> list[SearchHit]:
        vector = self._unit(query)
        ranked = sorted(self.index, key=lambda row: math.sumprod(vector, row[1]), reverse=True)
        return [SearchHit(p.text, (p.id,)) for p, _ in ranked[:top_k]]
