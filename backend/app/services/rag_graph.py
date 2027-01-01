from functools import lru_cache
from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.services.llm_client import get_llm_client
from app.services.vector_store import ChunkRecord, get_vector_store


class RAGState(TypedDict):
    question: str
    history: list[dict]
    document_ids: list[str] | None
    retrieved_chunks: list[ChunkRecord]
    context: str
    answer: str
    citations: list[dict]


def retrieve_node(state: RAGState) -> dict:
    llm = get_llm_client()
    store = get_vector_store()
    query_embedding = llm.embed_query(state["question"])
    chunks = store.search(
        query=state["question"],
        query_embedding=query_embedding,
        top_k=4,
        document_ids=state.get("document_ids"),
    )
    return {"retrieved_chunks": chunks}


def build_context_node(state: RAGState) -> dict:
    chunks = state.get("retrieved_chunks", [])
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
            }
        )

    return {
        "context": "\n\n---\n\n".join(context_parts),
        "citations": citations,
    }


def generate_node(state: RAGState) -> dict:
    llm = get_llm_client()
    answer = llm.generate_answer(
        question=state["question"],
        context=state.get("context", ""),
        history=state.get("history", []),
        citations=state.get("citations", []),
    )
    return {"answer": answer}


@lru_cache
def _compiled_graph():
    workflow = StateGraph(RAGState)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("build_context", build_context_node)
    workflow.add_node("generate", generate_node)

    workflow.set_entry_point("retrieve")
    workflow.add_edge("retrieve", "build_context")
    workflow.add_edge("build_context", "generate")
    workflow.add_edge("generate", END)

    return workflow.compile()


def run_rag_pipeline(
    question: str,
    history: list[dict] | None = None,
    document_ids: list[str] | None = None,
) -> tuple[str, list[dict]]:
    """Invoke the compiled LangGraph RAG workflow and return (answer, citations)."""
    graph = _compiled_graph()
    result = graph.invoke(
        {
            "question": question,
            "history": history or [],
            "document_ids": document_ids,
            "retrieved_chunks": [],
            "context": "",
            "answer": "",
            "citations": [],
        }
    )
    return result["answer"], result["citations"]
