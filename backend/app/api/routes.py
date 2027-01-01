import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.database import get_db
from app.db.models import Conversation, Document, Message
from app.schemas.rag import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    DocumentOut,
    HealthResponse,
    MessageOut,
)
from app.services.llm_client import get_llm_client
from app.services.pdf_processor import extract_and_chunk_pdf
from app.services.rag_graph import run_rag_pipeline
from app.services.vector_store import get_vector_store

router = APIRouter()


def _serialize_message(msg: Message) -> MessageOut:
    try:
        raw_citations = json.loads(msg.citations_json or "[]")
    except json.JSONDecodeError:
        raw_citations = []
    return MessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        citations=[Citation(**c) for c in raw_citations],
        created_at=msg.created_at,
    )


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
            "vector_store": "in-memory" if demo else "opensearch",
            "llm": "demo-extractive" if demo else settings.gemini_model,
            "orchestrator": "langgraph",
        },
    )


@router.get("/api/documents", response_model=list[DocumentOut], tags=["documents"])
def list_documents(db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).order_by(desc(Document.created_at))).all()
    return docs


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

    doc = Document(
        filename=filename,
        page_count=page_count,
        chunk_count=len(chunks),
        file_size_bytes=len(file_bytes),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if chunks:
        llm = get_llm_client()
        store = get_vector_store()
        embeddings = llm.embed_texts([c["text"] for c in chunks], task_type="RETRIEVAL_DOCUMENT")
        store.index_chunks(doc.id, chunks, embeddings)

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
    if payload.conversation_id:
        conv = db.get(Conversation, payload.conversation_id)
        if not conv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found."
            )
    else:
        short_title = payload.message.strip()
        if len(short_title) > 48:
            short_title = short_title[:45].rstrip() + "..."
        conv = Conversation(title=short_title or "New chat")
        db.add(conv)
        db.flush()

    history = [{"role": m.role, "content": m.content} for m in conv.messages[-6:]]

    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=payload.message.strip(),
        citations_json="[]",
    )
    db.add(user_msg)
    db.flush()

    answer, citations = run_rag_pipeline(
        question=payload.message.strip(),
        history=history,
        document_ids=payload.document_ids or None,
    )

    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer,
        citations_json=json.dumps(citations),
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
