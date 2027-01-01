import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.database import SessionLocal, get_db
from app.db.models import Conversation, Document, DocumentChunk, Message
from app.schemas.rag import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    DocumentChunkOut,
    DocumentOut,
    HealthResponse,
    MessageOut,
)
from app.services.llm_client import get_llm_client
from app.services.pdf_processor import extract_and_chunk_pdf
from app.services.rag_graph import run_rag_pipeline, run_rag_retrieval
from app.services.vector_store import get_vector_store

router = APIRouter()


def _serialize_message(msg: Message) -> MessageOut:
    try:
        raw_citations = json.loads(msg.citations_json or "[]")
    except json.JSONDecodeError:
        raw_citations = []
    try:
        raw_steps = json.loads(msg.pipeline_trace_json or "[]")
    except json.JSONDecodeError:
        raw_steps = []
    return MessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        citations=[Citation(**c) for c in raw_citations],
        pipeline_steps=raw_steps if isinstance(raw_steps, list) else [],
        created_at=msg.created_at,
    )


def _get_or_create_conversation(db: Session, conversation_id: str | None, first_message: str) -> Conversation:
    if conversation_id:
        conv = db.get(Conversation, conversation_id)
        if not conv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found."
            )
        return conv

    short_title = first_message.strip()
    if len(short_title) > 48:
        short_title = short_title[:45].rstrip() + "..."
    conv = Conversation(title=short_title or "New chat")
    db.add(conv)
    db.flush()
    return conv


def _sse_event(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health_check():
    settings = get_settings()
    demo = settings.effective_demo_mode
    db_type = "sqlite" if settings.database_url.startswith("sqlite") else "postgresql"
    return HealthResponse(
        status="ok",
        mode="demo" if demo else "live",
        services={
            "database": db_type,
            "vector_store": "local-hybrid-rrf" if demo else "opensearch",
            "llm": "local-extractive" if demo else settings.gemini_model,
            "orchestrator": "langgraph-conditional",
        },
    )


@router.get("/api/documents", response_model=list[DocumentOut], tags=["documents"])
def list_documents(db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).order_by(desc(Document.created_at))).all()
    return docs


@router.get(
    "/api/documents/{doc_id}/chunks",
    response_model=list[DocumentChunkOut],
    tags=["documents"],
)
def list_document_chunks(doc_id: str, db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc_id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    return chunks


@router.post(
    "/api/documents/upload",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
)
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = file.filename or "document.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files are supported.",
        )

    file_bytes = await file.read()
    try:
        page_count, chunks = extract_and_chunk_pdf(file_bytes, filename)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No extractable text found in PDF. Scanned/image-only PDFs require OCR.",
        )

    doc = Document(
        filename=filename,
        page_count=page_count,
        chunk_count=len(chunks),
        file_size_bytes=len(file_bytes),
    )
    db.add(doc)
    db.flush()

    db.add_all(
        [
            DocumentChunk(
                document_id=doc.id,
                page=c["page"],
                chunk_index=c["chunk_index"],
                text=c["text"],
            )
            for c in chunks
        ]
    )

    try:
        llm = get_llm_client()
        store = get_vector_store()
        embeddings = llm.embed_texts([c["text"] for c in chunks], task_type="RETRIEVAL_DOCUMENT")
        store.index_chunks(doc.id, chunks, embeddings)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to index PDF chunks: {exc}",
        ) from exc

    db.refresh(doc)
    return doc


@router.delete(
    "/api/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["documents"],
)
def delete_document(doc_id: str, db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    get_vector_store().delete_document(doc_id)
    db.delete(doc)
    db.commit()


@router.get("/api/conversations", response_model=list[ConversationOut], tags=["conversations"])
def list_conversations(db: Session = Depends(get_db)):
    rows = db.execute(
        select(
            Conversation,
            func.count(Message.id).label("message_count"),
        )
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .group_by(Conversation.id)
        .order_by(desc(Conversation.updated_at))
    ).all()

    return [
        ConversationOut(
            id=conv.id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            message_count=count,
        )
        for conv, count in rows
    ]


@router.post(
    "/api/conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    tags=["conversations"],
)
def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db)):
    conv = Conversation(title=payload.title.strip() or "New chat")
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationOut(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        message_count=0,
    )


@router.patch(
    "/api/conversations/{conversation_id}",
    response_model=ConversationOut,
    tags=["conversations"],
)
def rename_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    db: Session = Depends(get_db),
):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    conv.title = payload.title.strip()
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conv)
    msg_count = db.scalar(
        select(func.count(Message.id)).where(Message.conversation_id == conv.id)
    ) or 0
    return ConversationOut(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        message_count=msg_count,
    )


@router.get(
    "/api/conversations/{conversation_id}",
    response_model=ConversationDetail,
    tags=["conversations"],
)
def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[_serialize_message(m) for m in conv.messages],
    )


@router.get(
    "/api/conversations/{conversation_id}/export",
    response_class=PlainTextResponse,
    tags=["conversations"],
)
def export_conversation(conversation_id: str, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    lines = [
        f"# {conv.title}",
        "",
        f"*Exported from StudyRAG · {len(conv.messages)} messages*",
        "",
    ]
    for msg in conv.messages:
        role_label = "User" if msg.role == "user" else "Assistant"
        lines.append(f"## {role_label}")
        lines.append("")
        lines.append(msg.content)
        lines.append("")
        try:
            citations = json.loads(msg.citations_json or "[]")
        except json.JSONDecodeError:
            citations = []
        if citations:
            lines.append("**Sources:**")
            for cit in citations:
                score_pct = round(float(cit.get("score", 0.0)) * 100)
                lines.append(
                    f"- `{cit.get('filename', 'document')}` (p. {cit.get('page', 1)}, {score_pct}% match): {cit.get('snippet', '')}"
                )
            lines.append("")

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", conv.title).strip("-").lower() or "conversation"
    return PlainTextResponse(
        content="\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{slug}.md"'},
    )


@router.delete(
    "/api/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["conversations"],
)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.delete(conv)
    db.commit()


@router.post("/api/chat", response_model=ChatResponse, tags=["chat"])
def chat(payload: ChatRequest, db: Session = Depends(get_db)):
    conv = _get_or_create_conversation(db, payload.conversation_id, payload.message)
    history = [{"role": m.role, "content": m.content} for m in conv.messages[-6:]]

    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=payload.message.strip(),
        citations_json="[]",
        pipeline_trace_json="[]",
    )
    db.add(user_msg)
    db.flush()

    answer, citations, pipeline_steps = run_rag_pipeline(
        question=payload.message.strip(),
        history=history,
        document_ids=payload.document_ids or None,
    )

    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer,
        citations_json=json.dumps(citations),
        pipeline_trace_json=json.dumps(pipeline_steps),
    )
    db.add(assistant_msg)
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(conv)

    return ChatResponse(
        conversation_id=conv.id,
        title=conv.title,
        user_message=_serialize_message(user_msg),
        assistant_message=_serialize_message(assistant_msg),
    )


@router.post("/api/chat/stream", tags=["chat"])
def chat_stream(payload: ChatRequest, db: Session = Depends(get_db)):
    question = payload.message.strip()
    conv = _get_or_create_conversation(db, payload.conversation_id, question)
    history = [{"role": m.role, "content": m.content} for m in conv.messages[-6:]]

    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=question,
        citations_json="[]",
        pipeline_trace_json="[]",
    )
    db.add(user_msg)
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user_msg)
    db.refresh(conv)

    conv_id = conv.id
    conv_title = conv.title
    user_msg_out = _serialize_message(user_msg).model_dump(mode="json")
    document_ids = payload.document_ids or None

    def event_generator():
        context, internal_citations, public_citations, retrieval_steps = run_rag_retrieval(
            question=question,
            history=history,
            document_ids=document_ids,
        )
        full_steps = [*retrieval_steps, "generate"]

        yield _sse_event(
            "meta",
            {
                "conversation_id": conv_id,
                "title": conv_title,
                "user_message": user_msg_out,
                "citations": public_citations,
                "pipeline_steps": full_steps,
            },
        )

        llm = get_llm_client()
        chunks: list[str] = []
        for token in llm.stream_answer(question, context, history, internal_citations):
            chunks.append(token)
            yield _sse_event("token", {"token": token})

        full_answer = "".join(chunks).strip() or "No response generated."

        with SessionLocal() as stream_db:
            assistant_msg = Message(
                conversation_id=conv_id,
                role="assistant",
                content=full_answer,
                citations_json=json.dumps(public_citations),
                pipeline_trace_json=json.dumps(full_steps),
            )
            stream_db.add(assistant_msg)
            target_conv = stream_db.get(Conversation, conv_id)
            if target_conv:
                target_conv.updated_at = datetime.now(timezone.utc)
            stream_db.commit()
            stream_db.refresh(assistant_msg)
            assistant_out = _serialize_message(assistant_msg).model_dump(mode="json")

        yield _sse_event("done", {"assistant_message": assistant_out})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
