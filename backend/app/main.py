from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import get_settings
from app.db.database import SessionLocal, init_db
from app.services.llm_client import get_llm_client
from app.services.vector_store import InMemoryVectorStore, get_vector_store


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    store = get_vector_store()
    if isinstance(store, InMemoryVectorStore):
        with SessionLocal() as db:
            store.sync_from_db(db, get_llm_client())
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="StudyRAG API",
        description="PDF RAG Chatbot API powered by FastAPI, LangGraph, OpenSearch, PostgreSQL, and Gemini.",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
