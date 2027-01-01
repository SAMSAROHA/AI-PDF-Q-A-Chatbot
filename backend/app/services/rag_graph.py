import re
from functools import lru_cache
from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.services.llm_client import STOP_WORDS, get_llm_client
from app.services.vector_store import ChunkRecord, get_vector_store

RELEVANCE_THRESHOLD = 0.08
PRONOUN_RE = re.compile(r"\b(it|its|this|that|they|them|those|these)\b", re.IGNORECASE)


class RAGState(TypedDict):
    question: str
    effective_query: str
    history: list[dict]
    document_ids: list[str] | None
    retrieved_chunks: list[ChunkRecord]
    graded_chunks: list[ChunkRecord]
    retry_count: int
    context: str
    answer: str
    citations: list[dict]
    pipeline_steps: list[str]


def rewrite_query_node(state: RAGState) -> dict:
    steps = [*state.get("pipeline_steps", []), "rewrite_query"]
    question = state["question"].strip()
    retry_count = state.get("retry_count", 0)
    history = state.get("history", [])

    if retry_count >= 1:
        # Broaden query on retry by keeping only meaningful content keywords
        keywords = [
            tok for tok in re.findall(r"[a-zA-Z0-9]{3,}", question)
            if tok.lower() not in STOP_WORDS
        ]
        effective = " ".join(keywords) if keywords else question
        return {"effective_query": effective, "pipeline_steps": steps}

    # Resolve simple follow-up references using last user question
    if history and PRONOUN_RE.search(question):
        prev_users = [m["content"] for m in history if m.get("role") == "user"]
        if prev_users:
            context_hint = " ".join(prev_users[-1].split()[:8])
            return {
                "effective_query": f"{context_hint} {question}",
                "pipeline_steps": steps,
            }

    return {"effective_query": question, "pipeline_steps": steps}


def retrieve_node(state: RAGState) -> dict:
    steps = [*state.get("pipeline_steps", []), "retrieve"]
    llm = get_llm_client()
    store = get_vector_store()
    query = state.get("effective_query") or state["question"]
    query_embedding = llm.embed_query(query)
    chunks = store.search(
        query=query,
        query_embedding=query_embedding,
        top_k=4,
        document_ids=state.get("document_ids"),
    )
    return {"retrieved_chunks": chunks, "pipeline_steps": steps}


def grade_documents_node(state: RAGState) -> dict:
    steps = [*state.get("pipeline_steps", []), "grade_documents"]
    chunks = state.get("retrieved_chunks", [])
    retry_count = state.get("retry_count", 0)

    passed = [c for c in chunks if c.score >= RELEVANCE_THRESHOLD]
    if not passed and chunks and retry_count >= 1:
        # After one retry, keep top-2 chunks with positive score rather than returning empty
        passed = [c for c in chunks if c.score > 0][:2]

    next_retry = retry_count + 1 if not passed else retry_count
    return {
        "graded_chunks": passed,
        "retry_count": next_retry,
        "pipeline_steps": steps,
    }


def _should_retry(state: RAGState) -> str:
    if not state.get("graded_chunks") and state.get("retry_count", 0) == 1:
        return "retry"
    return "continue"


def build_context_node(state: RAGState) -> dict:
    steps = [*state.get("pipeline_steps", []), "build_context"]
    chunks = state.get("graded_chunks", [])
    context_parts: list[str] = []
    citations: list[dict] = []

    for chunk in chunks:
        context_parts.append(
            f"[{chunk.filename}, p. {chunk.page}] (score={chunk.score})\n{chunk.text}"
        )
        snippet = chunk.text if len(chunk.text) <= 280 else f"{chunk.text[:277]}..."
        citations.append(
            {
                "doc_id": chunk.doc_id,
                "filename": chunk.filename,
                "page": chunk.page,
                "chunk_index": chunk.chunk_index,
                "score": chunk.score,
                "snippet": snippet,
                "full_text": chunk.text,
            }
        )

    return {
        "context": "\n\n---\n\n".join(context_parts),
        "citations": citations,
        "pipeline_steps": steps,
    }


def generate_node(state: RAGState) -> dict:
    steps = [*state.get("pipeline_steps", []), "generate"]
    llm = get_llm_client()
    answer = llm.generate_answer(
        question=state["question"],
        context=state.get("context", ""),
        history=state.get("history", []),
        citations=state.get("citations", []),
    )
    return {"answer": answer, "pipeline_steps": steps}


def _build_base_workflow() -> StateGraph:
    workflow = StateGraph(RAGState)
    workflow.add_node("rewrite_query", rewrite_query_node)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("grade_documents", grade_documents_node)
    workflow.add_node("build_context", build_context_node)

    workflow.set_entry_point("rewrite_query")
    workflow.add_edge("rewrite_query", "retrieve")
    workflow.add_edge("retrieve", "grade_documents")
    workflow.add_conditional_edges(
        "grade_documents",
        _should_retry,
        {
            "retry": "rewrite_query",
            "continue": "build_context",
        },
    )
    return workflow


@lru_cache
def _compiled_retrieval_graph():
    workflow = _build_base_workflow()
    workflow.add_edge("build_context", END)
    return workflow.compile()


@lru_cache
def _compiled_graph():
    workflow = _build_base_workflow()
    workflow.add_node("generate", generate_node)
    workflow.add_edge("build_context", "generate")
    workflow.add_edge("generate", END)
    return workflow.compile()


def _initial_state(
    question: str,
    history: list[dict] | None = None,
    document_ids: list[str] | None = None,
) -> RAGState:
    return {
        "question": question,
        "effective_query": question,
        "history": history or [],
        "document_ids": document_ids,
        "retrieved_chunks": [],
        "graded_chunks": [],
        "retry_count": 0,
        "context": "",
        "answer": "",
        "citations": [],
        "pipeline_steps": [],
    }


def _public_citations(citations: list[dict]) -> list[dict]:
    return [
        {k: v for k, v in cit.items() if k != "full_text"}
        for cit in citations
    ]


def run_rag_retrieval(
    question: str,
    history: list[dict] | None = None,
    document_ids: list[str] | None = None,
) -> tuple[str, list[dict], list[dict], list[str]]:
    """Run up to build_context for SSE streaming generation.

    Returns (context, internal_citations, public_citations, pipeline_steps).
    """
    graph = _compiled_retrieval_graph()
    result = graph.invoke(_initial_state(question, history, document_ids))
    internal = result["citations"]
    return result["context"], internal, _public_citations(internal), result["pipeline_steps"]


def run_rag_pipeline(
    question: str,
    history: list[dict] | None = None,
    document_ids: list[str] | None = None,
) -> tuple[str, list[dict], list[str]]:
    """Invoke the full conditional LangGraph RAG workflow."""
    graph = _compiled_graph()
    result = graph.invoke(_initial_state(question, history, document_ids))
    return result["answer"], _public_citations(result["citations"]), result["pipeline_steps"]
