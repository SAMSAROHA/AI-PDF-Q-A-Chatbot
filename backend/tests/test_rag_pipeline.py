from app.services.llm_client import _local_embed
from app.services.pdf_processor import _chunk_text
from app.services.rag_graph import run_rag_pipeline
from app.services.vector_store import InMemoryVectorStore, get_vector_store


def test_semantic_chunking_respects_size_and_overlap():
    text = (
        "First paragraph introduces vector databases and semantic search.\n\n"
        "Second paragraph explains how BM25 lexical scoring complements dense embeddings. "
        "Combining both signals with Reciprocal Rank Fusion improves recall across diverse queries."
    )
    chunks = _chunk_text(text, chunk_size=110, chunk_overlap=25)
    assert len(chunks) >= 2
    assert all(len(c) <= 135 for c in chunks)


def test_hybrid_rrf_vector_store_ranks_relevant_chunk_first():
    store = InMemoryVectorStore(seed_samples=False)
    docs = [
        {"filename": "os.pdf", "page": 1, "chunk_index": 0, "text": "Virtual memory uses page tables and TLB caching for address translation."},
        {"filename": "db.pdf", "page": 2, "chunk_index": 0, "text": "B-trees maintain sorted keys to accelerate range queries on disk."},
    ]
    embeddings = [_local_embed(d["text"]) for d in docs]
    store.index_chunks("doc-1", docs, embeddings)

    q = "How do page tables support virtual memory?"
    results = store.search(q, _local_embed(q), top_k=2)
    assert len(results) == 2
    assert results[0].filename == "os.pdf"
    assert results[0].score >= results[1].score


def test_conditional_langgraph_pipeline_trace():
    get_vector_store.cache_clear()
    answer, citations, steps = run_rag_pipeline(
        question="Explain gradient descent and learning rate",
        history=[],
    )
    assert "rewrite_query" in steps
    assert "retrieve" in steps
    assert "grade_documents" in steps
    assert "build_context" in steps
    assert "generate" in steps
    assert len(citations) >= 1
    assert "Machine_Learning_Notes.pdf" in answer


def test_index_chunks_clears_seeded_samples():
    store = InMemoryVectorStore(seed_samples=True)
    assert any(r.doc_id == "sample-ml-notes" for r, _ in store._items)

    docs = [{"filename": "custom.pdf", "page": 1, "chunk_index": 0, "text": "Quantum entanglement links particles."}]
    store.index_chunks("custom-1", docs, [_local_embed(docs[0]["text"])])

    assert not any(r.doc_id == "sample-ml-notes" for r, _ in store._items)
    assert len(store._items) == 1
    assert store._items[0][0].filename == "custom.pdf"


def test_unrelated_query_scores_zero_and_triggers_retry():
    store = InMemoryVectorStore(seed_samples=False)
    docs = [{"filename": "ml.pdf", "page": 1, "chunk_index": 0, "text": "Gradient descent optimizes loss functions."}]
    store.index_chunks("doc-ml", docs, [_local_embed(docs[0]["text"])])

    unrelated = "xylophone recipe ingredients"
    results = store.search(unrelated, _local_embed(unrelated), top_k=2)
    assert len(results) == 1
    assert results[0].score == 0.0

    _, citations, steps = run_rag_pipeline(question="xylophone recipe ingredients", history=[])
    assert steps.count("rewrite_query") == 2
    assert steps.count("grade_documents") == 2
    assert citations == []
