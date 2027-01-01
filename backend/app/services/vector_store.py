import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from app.config import Settings, get_settings

RRF_K = 60


@dataclass
class ChunkRecord:
    doc_id: str
    filename: str
    page: int
    chunk_index: int
    text: str
    score: float = 0.0


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{2,}", text.lower())


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _bm25_scores(query_tokens: list[str], docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n = len(docs_tokens)
    if n == 0 or not query_tokens:
        return [0.0] * n

    avgdl = sum(len(d) for d in docs_tokens) / max(n, 1)
    df: Counter[str] = Counter()
    for tokens in docs_tokens:
        for tok in set(tokens):
            df[tok] += 1

    scores: list[float] = []
    for tokens in docs_tokens:
        dl = len(tokens)
        tf = Counter(tokens)
        score = 0.0
        for q in query_tokens:
            freq = tf.get(q, 0)
            if freq == 0:
                continue
            doc_freq = df.get(q, 0)
            idf = math.log(1.0 + (n - doc_freq + 0.5) / (doc_freq + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / max(avgdl, 1e-6)))
            score += idf * ((freq * (k1 + 1.0)) / max(denom, 1e-6))
        scores.append(score)
    return scores


class InMemoryVectorStore:
    """Local hybrid BM25 + cosine vector store using Reciprocal Rank Fusion (RRF)."""

    def __init__(self, seed_samples: bool = True):
        self._items: list[tuple[ChunkRecord, list[float]]] = []
        self._is_seeded = seed_samples
        if seed_samples:
            self._seed_demo_chunks()

    def _seed_demo_chunks(self) -> None:
        from app.services.llm_client import _local_embed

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
            self._items.append((record, _local_embed(record.text)))

    def sync_from_db(self, db_session, llm_client) -> None:
        """Reload persisted DocumentChunk rows into memory on server startup."""
        from sqlalchemy import select

        from app.db.models import Document, DocumentChunk

        rows = db_session.execute(
            select(DocumentChunk, Document.filename)
            .join(Document, Document.id == DocumentChunk.document_id)
            .order_by(Document.created_at.asc(), DocumentChunk.chunk_index.asc())
        ).all()

        if not rows:
            return

        texts = [chunk.text for chunk, _ in rows]
        embeddings = llm_client.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")
        self._items = [
            (
                ChunkRecord(
                    doc_id=chunk.document_id,
                    filename=filename,
                    page=chunk.page,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                ),
                emb,
            )
            for (chunk, filename), emb in zip(rows, embeddings)
        ]
        self._is_seeded = False

    def index_chunks(self, doc_id: str, chunks: list[dict], embeddings: list[list[float]]) -> None:
        if self._is_seeded:
            self._items.clear()
            self._is_seeded = False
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
        candidates = [
            (record, emb)
            for record, emb in self._items
            if allowed is None or record.doc_id in allowed
        ]
        if not candidates:
            return []

        q_tokens = _tokenize(query)
        docs_tokens = [_tokenize(r.text) for r, _ in candidates]
        bm25 = _bm25_scores(q_tokens, docs_tokens)
        cosines = [max(_cosine(query_embedding, emb), 0.0) for _, emb in candidates]

        # Reciprocal Rank Fusion (RRF) over BM25 and cosine rankings
        bm25_order = sorted(range(len(candidates)), key=lambda i: bm25[i], reverse=True)
        vec_order = sorted(range(len(candidates)), key=lambda i: cosines[i], reverse=True)
        bm25_rank = {idx: rank for rank, idx in enumerate(bm25_order, start=1)}
        vec_rank = {idx: rank for rank, idx in enumerate(vec_order, start=1)}

        max_rrf = 2.0 / (RRF_K + 1)
        scored: list[ChunkRecord] = []
        for idx, (record, _) in enumerate(candidates):
            if bm25[idx] == 0.0 and cosines[idx] == 0.0:
                final_score = 0.0
            else:
                rrf = (1.0 / (RRF_K + bm25_rank[idx])) + (1.0 / (RRF_K + vec_rank[idx]))
                norm_rrf = rrf / max_rrf
                lexical_hit = 1.0 if bm25[idx] > 0 else 0.0
                final_score = round(
                    min(1.0, 0.55 * norm_rrf * (0.4 + 0.6 * lexical_hit) + 0.45 * cosines[idx]),
                    4,
                )
            scored.append(
                ChunkRecord(
                    doc_id=record.doc_id,
                    filename=record.filename,
                    page=record.page,
                    chunk_index=record.chunk_index,
                    text=record.text,
                    score=final_score,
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

    def ping(self) -> bool:
        try:
            return bool(self.client.ping())
        except Exception:
            return False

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
        results: list[ChunkRecord] = []
        for hit in hits:
            raw_score = float(hit.get("_score") or 0.0)
            norm_score = round(raw_score / (raw_score + 1.0), 4) if raw_score > 0.0 else 0.0
            results.append(
                ChunkRecord(
                    doc_id=hit["_source"]["doc_id"],
                    filename=hit["_source"]["filename"],
                    page=hit["_source"]["page"],
                    chunk_index=hit["_source"]["chunk_index"],
                    text=hit["_source"]["text"],
                    score=norm_score,
                )
            )
        return results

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
