# StudyRAG — PDF RAG Chatbot

StudyRAG is a full-stack Retrieval-Augmented Generation (RAG) chatbot for uploading PDFs (such as study notes, textbooks, and technical documents) and asking grounded questions with page-level source citations.

Everything is built and ready to run **100% locally/offline** out of the box (SQLite/PostgreSQL persistence, semantic PDF chunking, hybrid BM25 + vector Reciprocal Rank Fusion retrieval, conditional LangGraph orchestration, SSE streaming, chunk inspection, Markdown export, and dark/light themes). Connecting online services (**Google Gemini API** and a live **OpenSearch** cluster) is simply a `.env` switch away.

---

## Project Status

| Component | Status | Notes |
| --- | --- | --- |
| **React.js Chat UI** | Complete | Drag-and-drop PDF upload, document filters, Chunk Inspector modal, sidebar search, inline conversation rename, SSE token streaming, LangGraph trace badges, Markdown export, Dark/Light themes, offline browser mode |
| **FastAPI Backend** | Complete | REST + SSE streaming endpoints, Pydantic v2 schemas, SQLAlchemy 2.0 ORM, Alembic migration scaffold, Ruff lint config |
| **PDF Ingestion** | Complete | 25 MB size guard, `pypdf` extraction, paragraph/sentence-aware semantic chunking with overlap, DB chunk persistence |
| **LangGraph Flow** | Complete | Conditional `StateGraph`: `rewrite_query` → `retrieve` → `grade_documents` (retry loop) → `build_context` → `generate` |
| **Hybrid Retrieval** | Complete | Local BM25 + cosine vector **Reciprocal Rank Fusion (RRF)** with DB startup sync; pluggable `OpenSearchVectorStore` (k-NN + BM25) ready for live mode |
| **PostgreSQL / SQLite Persistence** | Complete | `documents`, `document_chunks`, `conversations`, `messages` (including `pipeline_trace_json`) + Alembic `0001_initial_schema` |
| **Google Gemini API** | Ready (plug-in) | Wired via `google-genai` (`gemini-helium` & `gemini-embedding-001`) behind `DEMO_MODE=false` + `GEMINI_API_KEY` |
| **Docker & CI/CD** | Complete | Multi-service `docker-compose.yml` + GitHub Actions (`ruff`, `pytest`, Vite build, GHCR Docker publish) |

---

## Architecture

```mermaid
flowchart LR
    UI["React.js UI (Vite)"] -->|REST + SSE /api/*| API["FastAPI Backend"]
    API -->|Persist docs, chunks & history| DB[("PostgreSQL / SQLite\n(Alembic migrations)")]
    API -->|Upload PDF| PDF["Semantic PDF Chunker\n(pypdf)"]
    PDF -->|Embed chunks| EMB["Local Hash / Gemini\n(gemini-embedding-001)"]
    EMB -->|Index vectors + text| VS[("Hybrid RRF Store /\nOpenSearch (k-NN + BM25)")]
    API -->|Run chat / stream| LG["Conditional LangGraph\nrewrite → retrieve → grade → build → generate"]
    LG -->|Top-k chunks| VS
    LG -->|Synthesize cited answer| LLM["Local Extractive / Gemini\n(gemini-helium)"]
```

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the conditional LangGraph diagram, OpenSearch index mapping, database ER diagram, and CI/CD pipeline flow.

---

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Service status, active mode (`demo` / `live`), and component details |
| `GET` | `/api/documents` | List uploaded PDF documents and chunk counts |
| `GET` | `/api/documents/{doc_id}/chunks` | Inspect all extracted text chunks for a PDF |
| `POST` | `/api/documents/upload` | Upload PDF (max 25 MB), chunk semantically, persist to DB, and index |
| `DELETE` | `/api/documents/{doc_id}` | Delete a document, its chunks, and vector entries |
| `GET` | `/api/conversations` | List persistent chat conversations |
| `POST` | `/api/conversations` | Create a new conversation |
| `GET` | `/api/conversations/{id}` | Retrieve conversation messages, citations, and LangGraph trace |
| `PATCH` | `/api/conversations/{id}` | Rename a conversation |
| `GET` | `/api/conversations/{id}/export` | Download conversation transcript as Markdown |
| `DELETE` | `/api/conversations/{id}` | Delete a conversation and its messages |
| `POST` | `/api/chat` | Run conditional LangGraph RAG pipeline and persist turn |
| `POST` | `/api/chat/stream` | SSE streaming RAG endpoint (`meta`, `token`, `done` events) |

---

## Quick Start

### 1. Local Backend + Frontend (No API Key Needed)

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 2. Frontend-Only Offline Preview

If the backend is not running, the React UI automatically runs in **Offline Browser Mode** with sample study notes, chunk inspection, streaming responses, theme toggle, and Markdown export:

```bash
cd frontend
npm install
npm run dev
```

### 3. Tests & Linting

```bash
cd backend
pytest -v
ruff check app tests
```

### 4. Full Docker Compose Stack (PostgreSQL + OpenSearch)

Copy `.env.example` to `.env`, then set `DEMO_MODE=false` and your `GEMINI_API_KEY` when ready to go live:

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & Swagger docs: `http://localhost:8000/docs`
- OpenSearch: `http://localhost:9200`
- PostgreSQL: `localhost:5432`
