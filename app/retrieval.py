from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .config import Settings
from .db import Database
from .llm import LocalModelUnavailable, OllamaGateway


@dataclass(slots=True)
class RetrievedChunk:
    id: str
    document_id: str
    filename: str
    content: str
    page: int | None
    section: str | None
    score: float


class HybridRetriever:
    def __init__(self, db: Database, models: OllamaGateway, settings: Settings):
        self.db = db
        self.models = models
        self.settings = settings
        self._tfidf_cache: dict[tuple[str, ...], tuple[int, TfidfVectorizer, Any]] = {}

    def invalidate_cache(self) -> None:
        self._tfidf_cache.clear()

    def _should_use_ollama_embeddings(self) -> bool:
        if self.settings.embedding_provider != "ollama":
            return False
        if self.models.provider != "ollama" and (
            "127.0.0.1" in self.settings.ollama_url
            or "localhost" in self.settings.ollama_url
        ):
            return False
        return True

    async def index_chunks(self, chunks: list[dict]) -> bool:
        self.invalidate_cache()
        if not self._should_use_ollama_embeddings() or not chunks:
            return False
        batch_size = 16
        try:
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start : start + batch_size]
                vectors = await self.models.embeddings([item["content"] for item in batch])
                if len(vectors) != len(batch):
                    raise LocalModelUnavailable("Embedding count did not match chunk count")
                self.db.save_embeddings(
                    self.settings.embed_model,
                    [(item["id"], vector) for item, vector in zip(batch, vectors)],
                )
            return True
        except LocalModelUnavailable:
            return False

    @staticmethod
    def _lexical_scores(query: str, chunks: list[dict]) -> np.ndarray:
        corpus = [
            " ".join(
                part
                for part in (item.get("filename"), item.get("section"), item["content"])
                if part
            )
            for item in chunks
        ]
        try:
            vectorizer = TfidfVectorizer(
                stop_words="english",
                ngram_range=(1, 2),
                sublinear_tf=True,
                max_features=50000,
            )
            matrix = vectorizer.fit_transform(corpus)
            query_vector = vectorizer.transform([query])
            scores = (matrix @ query_vector.T).toarray().ravel()
        except ValueError:
            scores = np.zeros(len(chunks), dtype=np.float32)
        maximum = float(scores.max()) if scores.size else 0.0
        return scores / maximum if maximum > 0 else scores

    def _cached_lexical_scores(
        self,
        query: str,
        chunks: list[dict],
        document_ids: list[str] | None = None,
        workspace_id: str = "default",
    ) -> np.ndarray:
        cache_key = (workspace_id, *sorted(document_ids or ()))
        signature = hash(tuple(item.get("id", index) for index, item in enumerate(chunks)))
        cached = self._tfidf_cache.get(cache_key)
        try:
            if cached and cached[0] == signature:
                _, vectorizer, matrix = cached
            else:
                corpus = [
                    " ".join(
                        part
                        for part in (item.get("filename"), item.get("section"), item["content"])
                        if part
                    )
                    for item in chunks
                ]
                vectorizer = TfidfVectorizer(
                    stop_words="english",
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    max_features=50000,
                )
                matrix = vectorizer.fit_transform(corpus)
                if len(self._tfidf_cache) > 16:
                    self._tfidf_cache.clear()
                self._tfidf_cache[cache_key] = (signature, vectorizer, matrix)
            query_vector = vectorizer.transform([query])
            scores = (matrix @ query_vector.T).toarray().ravel()
        except ValueError:
            scores = np.zeros(len(chunks), dtype=np.float32)
        maximum = float(scores.max()) if scores.size else 0.0
        return scores / maximum if maximum > 0 else scores

    async def search(
        self,
        query: str,
        top_k: int,
        document_ids: list[str] | None = None,
        workspace_id: str = "default",
    ) -> tuple[list[RetrievedChunk], str]:
        chunks = self.db.get_chunks(document_ids, workspace_id=workspace_id)
        if not chunks:
            return [], "none"

        lexical = self._cached_lexical_scores(
            query, chunks, document_ids, workspace_id=workspace_id
        )
        final = lexical.copy()
        mode = "tfidf"

        if self._should_use_ollama_embeddings():
            embeddings = self.db.get_embeddings(
                self.settings.embed_model, [item["id"] for item in chunks]
            )
            if embeddings:
                try:
                    query_vector = (await self.models.embeddings([query]))[0]
                    q_norm = float(np.linalg.norm(query_vector))
                    dense = np.zeros(len(chunks), dtype=np.float32)
                    if q_norm > 0:
                        for index, item in enumerate(chunks):
                            vector = embeddings.get(item["id"])
                            if vector is None or vector.size != query_vector.size:
                                continue
                            denominator = float(np.linalg.norm(vector)) * q_norm
                            if denominator:
                                dense[index] = float(np.dot(vector, query_vector) / denominator)
                    # Map cosine similarity to [0, 1], then combine with lexical relevance.
                    dense = np.clip((dense + 1.0) / 2.0, 0.0, 1.0)
                    final = 0.68 * dense + 0.32 * lexical
                    mode = "hybrid-ollama-tfidf"
                except LocalModelUnavailable:
                    mode = "tfidf-fallback"
            else:
                mode = "tfidf-fallback"

        indices = np.argsort(-final, kind="stable")[:top_k]
        results = []
        for index in indices:
            item = chunks[int(index)]
            results.append(
                RetrievedChunk(
                    id=item["id"],
                    document_id=item["document_id"],
                    filename=item["filename"],
                    content=item["content"],
                    page=item["page"],
                    section=item["section"],
                    score=round(float(final[index]), 5),
                )
            )
        return results, mode
