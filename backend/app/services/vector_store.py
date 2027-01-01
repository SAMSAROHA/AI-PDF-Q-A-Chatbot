import math
import re
from dataclasses import dataclass
from functools import lru_cache

from app.config import Settings, get_settings


@dataclass
class ChunkRecord:
    doc_id: str
    filename: str
    page: int
    chunk_index: int
    text: str
    score: float = 0.0


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _keyword_overlap(query: str, text: str) -> float:
    q_tokens = set(re.findall(r"[a-z0-9]{2,}", query.lower()))
    if not q_tokens:
        return 0.0
    t_tokens = set(re.findall(r"[a-z0-9]{2,}", text.lower()))
    return len(q_tokens & t_tokens) / len(q_tokens)


class InMemoryVectorStore:
    """Lightweight hybrid (vector + keyword) store for Demo Mode and tests."""

    def __init__(self, seed_samples: bool = True):
        self._items: list[tuple[ChunkRecord, list[float]]] = []
        if seed_samples:
            self._seed_demo_chunks()

    def _seed_demo_chunks(self) -> None:
        from app.services.llm_client import _demo_embed

        samples = [
            ChunkRecord(
                doc_id="sample-ml-notes",
                filename="Machine_Learning_Notes.pdf",
                page=1,
                chunk_index=0,
                text=(
                    "Gradient descent is a first-order optimization algorithm that iteratively adjusts "
                    "model parameters in the opposite direction of the loss function gradient. The learning "
                    "rate controls step size: too high causes divergence, while too low slows convergence."
                ),
            ),
            ChunkRecord(
                doc_id="sample-ds-notes",
                filename="Distributed_Systems_Summary.pdf",
                page=2,
                chunk_index=0,
                text=(
                    "The CAP theorem states that a distributed data store can guarantee at most two of "
                    "Consistency, Availability, and Partition Tolerance simultaneously. Strong consistency "
                    "ensures every read sees the latest write, whereas eventual consistency prioritizes low latency."
                ),
            ),
        ]
        for record in samples:
            self._items.append((record, _demo_embed(record.text)))

    def index_chunks(self, doc_id: str, chunks: list[dict], embeddings: list[list[float]]) -> None:
        for chunk, emb in zip(chunks, embeddings):
            record = ChunkRecord(
                doc_id=doc_id,
                filename=chunk["filename"],
                page=chunk["page"],
                chunk_index=chunk["chunk_index"],
                text=chunk["text"],
            )
            self._items.append((record, emb))

    def search(
        self,
        query: str,
        query_embedding: list[float],
        top_k: int = 4,
        document_ids: list[str] | None = None,
    ) -> list[ChunkRecord]:
        allowed = set(document_ids) if document_ids else None
        scored: list[ChunkRecord] = []

        for record, emb in self._items:
            if allowed is not None and record.doc_id not in allowed:
                continue
            vec_score = max(_cosine(query_embedding, emb), 0.0)
            kw_score = _keyword_overlap(query, record.text)
            hybrid_score = round(0.65 * kw_score + 0.35 * vec_score, 4)
            scored.append(
                ChunkRecord(
                    doc_id=record.doc_id,
                    filename=record.filename,
                    page=record.page,
                    chunk_index=record.chunk_index,
                    text=record.text,
                    score=hybrid_score,
                )
            )

        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]

    def delete_document(self, doc_id: str) -> None:
        self._items = [(r, e) for r, e in self._items if r.doc_id != doc_id]


class OpenSearchVectorStore:
    """OpenSearch k-NN vector + BM25 hybrid retrieval store (live mode)."""

    def __init__(self, settings: Settings):
        from opensearchpy import OpenSearch

        self.index_name = settings.opensearch_index
        self.dims = settings.embedding_dimensions
        self.client = OpenSearch(hosts=[settings.opensearch_url])

    def ensure_index(self) -> None:
        if self.client.indices.exists(index=self.index_name):
            return
        body = {
            "settings": {
                "index": {
                    "knn": True,
                    "knn.algo_param.ef_search": 100,
                }
            },
            "mappings": {
                "properties": {
                    "doc_id": {"type": "keyword"},
                    "filename": {"type": "keyword"},
                    "page": {"type": "integer"},
                    "chunk_index": {"type": "integer"},
                    "text": {"type": "text"},
                    "embedding": {
                        "type": "knn_vector",
                        "dimension": self.dims,
                        "method": {
                            "name": "hnsw",
                            "space_type": "cosinesimil",
                            "engine": "lucene",
                        },
                    },
                }
            },
        }
        self.client.indices.create(index=self.index_name, body=body)

    def index_chunks(self, doc_id: str, chunks: list[dict], embeddings: list[list[float]]) -> None:
        self.ensure_index()
        for chunk, emb in zip(chunks, embeddings):
            body = {
                "doc_id": doc_id,
                "filename": chunk["filename"],
                "page": chunk["page"],
                "chunk_index": chunk["chunk_index"],
                "text": chunk["text"],
                "embedding": emb,
            }
            self.client.index(
                index=self.index_name,
                id=f"{doc_id}_{chunk['chunk_index']}",
                body=body,
            )
        self.client.indices.refresh(index=self.index_name)

    def search(
        self,
        query: str,
        query_embedding: list[float],
        top_k: int = 4,
        document_ids: list[str] | None = None,
    ) -> list[ChunkRecord]:
        self.ensure_index()
        knn_clause: dict = {"vector": query_embedding, "k": top_k}
        if document_ids:
            knn_clause["filter"] = {"terms": {"doc_id": document_ids}}

        body = {
            "size": top_k,
            "query": {
                "bool": {
                    "should": [
                        {"knn": {"embedding": knn_clause}},
                        {"match": {"text": query}},
                    ],
                    "filter": [{"terms": {"doc_id": document_ids}}] if document_ids else [],
                }
            },
        }
        resp = self.client.search(index=self.index_name, body=body)
        hits = resp.get("hits", {}).get("hits", [])
        return [
            ChunkRecord(
                doc_id=hit["_source"]["doc_id"],
                filename=hit["_source"]["filename"],
                page=hit["_source"]["page"],
                chunk_index=hit["_source"]["chunk_index"],
                text=hit["_source"]["text"],
                score=round(float(hit.get("_score", 0.0)), 4),
            )
            for hit in hits
        ]

    def delete_document(self, doc_id: str) -> None:
        if not self.client.indices.exists(index=self.index_name):
            return
        self.client.delete_by_query(
            index=self.index_name,
            body={"query": {"term": {"doc_id": doc_id}}},
        )


@lru_cache
def get_vector_store() -> InMemoryVectorStore | OpenSearchVectorStore:
    settings = get_settings()
    if settings.effective_demo_mode:
        return InMemoryVectorStore(seed_samples=True)
    return OpenSearchVectorStore(settings)
