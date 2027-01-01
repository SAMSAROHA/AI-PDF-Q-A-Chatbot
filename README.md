# StudyRAG — PDF RAG Chatbot

StudyRAG is a Retrieval-Augmented Generation (RAG) chatbot for uploading PDFs (such as study notes, textbooks, and technical documents) and asking grounded questions with page-level source citations.

The architecture pairs **OpenSearch** (hybrid k-NN vector + BM25 retrieval) with **LangGraph** (orchestrated search-and-answer state machine), **FastAPI** (document upload and chat APIs), **PostgreSQL** (persistent chat history and document metadata), **Google Gemini API** (`gemini-helium` & `gemini-embedding-001`), and a clean **React.js** chat interface — all containerized with **Docker** and automated via **GitHub Actions**.

---

## Project Status & Roadmap

This repository is currently at the **Phase 1 milestone** (visually demoable full-stack scaffold with working Demo Mode):

| Component | Phase 1 (Current) | Phase 2 (Planned Integration) |
| --- | --- | --- |
| **React.js Chat UI** | Complete — PDF upload dropzone, document filter toggles, chat history sidebar, expandable source citations, standalone visual demo fallback | Streaming token responses & inline PDF page preview |
| **FastAPI Backend** | Complete — REST endpoints, Pydantic schemas, SQLAlchemy 2.0 models, CORS, healthcheck | JWT user authentication & rate limiting |
| **PDF Ingestion** | Complete — `pypdf` page-by-page extraction and overlapping chunking | OCR fallback for scanned PDFs & table extraction |
| **LangGraph Flow** | Complete — `StateGraph` (`retrieve` → `build_context` → `generate`) | Relevance grading & conditional query-rewrite loop |
| **OpenSearch Vector Store** | Scaffolded — real k-NN (768-dim cosine) + BM25 index mapping & client, with in-memory fallback in Demo Mode | Live cluster tuning, hybrid RRF score normalization & index aliases |
| **PostgreSQL Persistence** | Ready — SQLAlchemy models for `documents`, `conversations`, `messages` (SQLite default in Demo Mode, PostgreSQL via `DATABASE_URL`) | Alembic migrations & multi-tenant user scoping |
| **Google Gemini API** | Ready — `google-genai` client wired for `gemini-helium` & `gemini-embedding-001`, with extractive Demo Mode fallback | Live API key integration & citation verification |
| **Docker & CI/CD** | Complete — multi-service `docker-compose.yml` + GitHub Actions tests, build, and GHCR image publishing | Cloud deployment job (ECS / Render / Fly.io) |

---

## Architecture

```mermaid
flowchart LR
    UI["React.js UI (Vite)"] -->|REST /api/*| API["FastAPI Backend"]
    API -->|Persist history & metadata| PG[("PostgreSQL")]
    API -->|Upload PDF| PDF["PDF Chunker (pypdf)"]
    PDF -->|Embed chunks| EMB["Gemini Embeddings\n(gemini-embedding-001)"]
    EMB -->|Index vectors + text| OS[("OpenSearch\n(k-NN + BM25)")]
    API -->|Run chat turn| LG["LangGraph Pipeline\n(retrieve → build_context → generate)"]
    LG -->|Retrieve top-k chunks| OS
    LG -->|Synthesize cited answer| LLM["Gemini API\n(gemini-helium)"]
```

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the LangGraph state machine, OpenSearch index mapping, PostgreSQL ER diagram, and CI/CD pipeline details.

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite 5, Lucide Icons, custom CSS |
| Backend API | FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 |
| RAG Orchestration | LangGraph (`StateGraph`) |
| Retrieval / Vector DB | OpenSearch (`opensearch-py`, k-NN + BM25 hybrid mapping) |
| Database | PostgreSQL 16 (SQLite supported automatically in Demo Mode) |
| LLM & Embeddings | Google Gemini API (`google-genai`: `gemini-helium`, `gemini-embedding-001`) |
| Containerization | Docker, Docker Compose, Nginx |
| CI/CD | GitHub Actions (`pytest`, Vite build, GHCR Docker publish) |

---

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Service status, active mode (`demo` / `live`), and backend configuration |
| `GET` | `/api/documents` | List uploaded PDF documents and chunk counts |
| `POST` | `/api/documents/upload` | Upload a PDF (`multipart/form-data`), extract/chunk text, embed, and index |
| `DELETE` | `/api/documents/{doc_id}` | Delete a document from metadata DB and vector store |
| `GET` | `/api/conversations` | List persistent chat conversations ordered by recent activity |
| `POST` | `/api/conversations` | Create a new empty conversation |
| `GET` | `/api/conversations/{id}` | Retrieve a conversation with full message history and citations |
| `DELETE` | `/api/conversations/{id}` | Delete a conversation and its messages |
| `POST` | `/api/chat` | Run the LangGraph RAG pipeline and persist user + assistant turns |

---

## Quick Start

### 1. Frontend-Only Visual Demo (Fastest)

You can visually explore the entire React.js UI immediately — if the backend is offline, it automatically activates **Standalone Visual Demo** mode with pre-loaded study notes and cited conversations.

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 2. Local Backend + Frontend (Demo Mode)

Run FastAPI + LangGraph locally using SQLite and the in-memory vector store (no API key or external services required):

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

Run backend tests:

```bash
cd backend
pytest -v
```

### 3. Full Docker Compose Stack (PostgreSQL + OpenSearch)

Copy `.env.example` to `.env`, set `DEMO_MODE=false` and your `GEMINI_API_KEY` when ready for live mode:

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & Swagger docs: `http://localhost:8000/docs`
- OpenSearch: `http://localhost:9200`
- PostgreSQL: `localhost:5432`
