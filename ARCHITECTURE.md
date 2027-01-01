# Architecture

This document details the internal design of **StudyRAG** across the conditional LangGraph pipeline, hybrid retrieval stores, PostgreSQL/SQLite persistence layer, SSE streaming protocol, and CI/CD workflow.

---

## 1. Conditional LangGraph RAG State Machine

Defined in `backend/app/services/rag_graph.py`, the graph tracks `RAGState`:

- `question` / `effective_query`: raw user query and rewritten query
- `history`: recent conversation turns loaded from the database
- `document_ids`: optional PDF filter list
- `retrieved_chunks` / `graded_chunks`: candidate and relevance-filtered `ChunkRecord` lists
- `retry_count`: bounds query-rewrite retries to 1 pass
- `context`, `answer`, `citations`, `pipeline_steps`

```mermaid
flowchart TD
    START([Start]) --> RQ["rewrite_query\nResolve follow-ups / broaden on retry"]
    RQ --> RET["retrieve\nHybrid BM25 + Cosine RRF / OpenSearch"]
    RET --> GR["grade_documents\nFilter chunks by relevance threshold"]
    GR -->|no chunks passed & retry_count == 1| RQ
    GR -->|continue| BC["build_context\nFormat excerpts + citation metadata"]
    BC --> GEN["generate\nSynthesize answer (Local / Gemini)"]
    GEN --> END([End])
```

Every assistant response records `pipeline_steps` (e.g. `rewrite_query → retrieve → grade_documents → build_context → generate`) in `messages.pipeline_trace_json` and displays it in the UI.

---

## 2. Hybrid Retrieval

- **Local mode (`DEMO_MODE=true`)**: `InMemoryVectorStore` combines **BM25** lexical scoring and **cosine vector similarity** via **Reciprocal Rank Fusion (RRF)** (`k=60`). On startup, `sync_from_db()` reloads persisted `document_chunks` from the database so uploaded PDFs survive restarts.
- **Live mode (`DEMO_MODE=false` + `GEMINI_API_KEY`)**: `OpenSearchVectorStore` creates the `pdf_chunks` index with an HNSW `knn_vector` (768-dim cosine similarity, `gemini-embedding-001`) plus an analyzed `text` field for BM25 matching.

---

## 3. Database Schema & Migrations

Managed via SQLAlchemy 2.0 (`backend/app/db/models.py`) and Alembic (`backend/alembic/versions/0001_initial_schema.py`):

```mermaid
erDiagram
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    CONVERSATIONS ||--o{ MESSAGES : contains
    DOCUMENTS {
        string id PK
        string filename
        int page_count
        int chunk_count
        int file_size_bytes
        datetime created_at
    }
    DOCUMENT_CHUNKS {
        string id PK
        string document_id FK
        int page
        int chunk_index
        text text
        datetime created_at
    }
    CONVERSATIONS {
        string id PK
        string title
        datetime created_at
        datetime updated_at
    }
    MESSAGES {
        string id PK
        string conversation_id FK
        string role
        text content
        text citations_json
        text pipeline_trace_json
        datetime created_at
    }
```

---

## 4. SSE Streaming Protocol (`POST /api/chat/stream`)

1. `event: meta` — `{conversation_id, title, user_message, citations, pipeline_steps}`
2. `event: token` — `{token}` (repeated progressively as the answer streams)
3. `event: done` — `{assistant_message}` (final persisted database message)

---

## 5. CI/CD Pipeline Flow

Defined in `.github/workflows/ci-cd.yml`:

```mermaid
flowchart LR
    PR["Pull Request / Push to main"] --> BT["backend-test\n(Python 3.12 + ruff + pytest)"]
    PR --> FB["frontend-build\n(Node 20 + vite build)"]
    BT --> DP["docker-publish\n(push to main only → ghcr.io)"]
    FB --> DP
```
