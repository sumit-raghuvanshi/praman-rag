from dataclasses import dataclass
from typing import Any, Literal

from google import genai
from google.genai import types
from qdrant_client import QdrantClient
from rank_bm25 import BM25Okapi

from src.config import Settings, get_settings
from src.ingest import tokenize

SearchMode = Literal["hybrid", "dense", "bm25"]


@dataclass
class RetrievedChunk:
    text: str
    source: str
    title: str
    section: str
    score: float
    chunk_id: str

    @classmethod
    def from_payload(cls, payload: dict[str, Any], score: float) -> "RetrievedChunk":
        return cls(
            text=str(payload["text"]),
            source=str(payload["source"]),
            title=str(payload["title"]),
            section=str(payload["section"]),
            score=score,
            chunk_id=str(payload["chunk_id"]),
        )


class HybridRetriever:
    def __init__(
        self,
        dense_client: genai.Client,
        qdrant: QdrantClient,
        bm25: BM25Okapi,
        documents: list[dict[str, Any]],
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.dense_client = dense_client
        self.qdrant = qdrant
        self.bm25 = bm25
        self.documents = documents
        self.document_tokens = [tokenize(str(document["text"])) for document in documents]

    def _embed_query(self, query: str) -> list[float]:
        response = self.dense_client.models.embed_content(
            model=self.settings.embedding_model,
            contents=query,
            config=types.EmbedContentConfig(output_dimensionality=self.settings.embedding_dimensions),
        )
        if not response.embeddings or response.embeddings[0].values is None:
            raise RuntimeError("Embedding provider returned no query vector")
        vector = list(response.embeddings[0].values)
        if len(vector) != self.settings.embedding_dimensions:
            raise RuntimeError("Embedding provider returned a query vector with an unexpected dimension")
        return vector

    def _dense_search(self, query: str, limit: int) -> list[RetrievedChunk]:
        response = self.qdrant.query_points(
            collection_name=self.settings.qdrant_collection,
            query=self._embed_query(query),
            limit=limit,
            with_payload=True,
        )
        return [
            RetrievedChunk.from_payload(result.payload or {}, float(result.score))
            for result in response.points
        ]

    def _bm25_search(self, query: str, limit: int) -> list[RetrievedChunk]:
        query_terms = tokenize(query)
        query_tokens = set(query_terms)
        if not query_tokens:
            return []
        scores = self.bm25.get_scores(query_terms)
        matching_indexes = [
            index
            for index, document_tokens in enumerate(self.document_tokens)
            if query_tokens.intersection(document_tokens)
        ]
        ranked_indexes = sorted(matching_indexes, key=lambda index: scores[index], reverse=True)
        return [
            RetrievedChunk.from_payload(self.documents[index], float(scores[index]))
            for index in ranked_indexes[:limit]
        ]

    def retrieve(
        self,
        query: str,
        mode: SearchMode = "hybrid",
        limit: int | None = None,
    ) -> list[RetrievedChunk]:
        if not query.strip():
            raise ValueError("Query must not be empty")
        candidate_count = limit or self.settings.retrieval_candidates
        dense: list[RetrievedChunk] = []
        lexical: list[RetrievedChunk] = []
        if mode in ("dense", "hybrid"):
            dense = self._dense_search(query, candidate_count)
        if mode in ("bm25", "hybrid"):
            lexical = self._bm25_search(query, candidate_count)
        if mode == "dense":
            return dense[:candidate_count]
        if mode == "bm25":
            return lexical[:candidate_count]
        return self._fuse(dense, lexical, candidate_count)

    def _fuse(
        self,
        dense: list[RetrievedChunk],
        lexical: list[RetrievedChunk],
        limit: int,
    ) -> list[RetrievedChunk]:
        scores: dict[str, float] = {}
        chunks: dict[str, RetrievedChunk] = {}
        for ranking in (dense, lexical):
            for rank, chunk in enumerate(ranking, start=1):
                scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + 1.0 / (
                    self.settings.rrf_k + rank
                )
                chunks.setdefault(chunk.chunk_id, chunk)
        ordered_ids = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)
        return [
            RetrievedChunk(
                text=chunks[chunk_id].text,
                source=chunks[chunk_id].source,
                title=chunks[chunk_id].title,
                section=chunks[chunk_id].section,
                score=scores[chunk_id],
                chunk_id=chunk_id,
            )
            for chunk_id in ordered_ids[:limit]
        ]
