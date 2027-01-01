from datetime import datetime

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    mode: str
    services: dict[str, str]


class DocumentOut(BaseModel):
    id: str
    filename: str
    page_count: int
    chunk_count: int
    file_size_bytes: int
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentChunkOut(BaseModel):
    id: str
    page: int
    chunk_index: int
    text: str

    model_config = {"from_attributes": True}


class Citation(BaseModel):
    doc_id: str
    filename: str
    page: int
    chunk_index: int
    score: float
    snippet: str


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(..., min_length=1, max_length=4000)
    document_ids: list[str] | None = None


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    citations: list[Citation] = []
    pipeline_steps: list[str] = []
    created_at: datetime


class ChatResponse(BaseModel):
    conversation_id: str
    title: str
    user_message: MessageOut
    assistant_message: MessageOut


class ConversationCreate(BaseModel):
    title: str = Field(default="New chat", max_length=200)


class ConversationUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationDetail(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = []
