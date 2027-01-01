from app.services.llm_client import _local_embed
from app.services.pdf_processor import _chunk_text
from app.services.rag_graph import run_rag_pipeline
from app.services.vector_store import InMemoryVectorStore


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
