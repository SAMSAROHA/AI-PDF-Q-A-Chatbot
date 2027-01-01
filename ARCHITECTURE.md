# Architecture

This document details the internal design of **StudyRAG** across the LangGraph orchestration pipeline, OpenSearch index mapping, PostgreSQL persistence layer, and GitHub Actions CI/CD workflow.

---

## 1. LangGraph RAG State Machine

The backend compiles a `langgraph.graph.StateGraph` over `RAGState`:

- `question`: user query string
- `history`: recent conversation messages loaded from PostgreSQL
- `document_ids`: optional list of document IDs to restrict retrieval scope
- `retrieved_chunks`: top-k `ChunkRecord` results from the vector store
- `context`: formatted, citation-tagged context string passed to the LLM
- `answer`: final grounded response text
- `citations`: structured list of `{doc_id, filename, page, chunk_index, score, snippet}`

```mermaid
flowchart TD
    START([Start]) --> R["retrieve_node\nEmbed query & fetch top-k chunks"]
    R --> B["build_context_node\nFormat chunks + build citation metadata"]
    B --> G["generate_node\nSynthesize grounded answer (Gemini / Demo)"]
    G --> END([End])

    G -.->|Phase 2 planned| GR["grade_documents / rewrite_query"]
```

In **Phase 2**, a conditional `grade_documents` edge will evaluate chunk relevance and loop back to `rewrite_query` if retrieved chunks score below threshold.

---

## 2. OpenSearch Index Mapping

When `DEMO_MODE=false`, `OpenSearchVectorStore.ensure_index()` creates the `pdf_chunks` index with both a dense `knn_vector` field (for semantic similarity via `gemini-embedding-001` at 768 dimensions) and a standard analyzed `text` field (for BM25 lexical matching):

```json
{
  "settings": {
    "index": {
      "knn": true,
      "knn.algo_param.ef_search": 100
    }
  },
  "mappings": {
    "properties": {
      "doc_id": { "type": "keyword" },
      "filename": { "type": "keyword" },
      "page": { "type": "integer" },
      "chunk_index": { "type": "integer" },
      "text": { "type": "text" },
      "embedding": {
        "type": "knn_vector",
        "dimension": 768,
        "method": {
          "name": "hnsw",
          "space_type": "cosinesimil",
          "engine": "lucene"
        }
      }
    }
  }
}
```

> **Note:** For `gemini-embedding-001` with requested dimensions `< 3072`, vectors are L2-normalized before indexing and querying.

---

## 3. PostgreSQL Schema

Chat history and document metadata are persisted using SQLAlchemy 2.0 ORM models (`backend/app/db/models.py`). In Demo Mode and unit tests, the same models run seamlessly against SQLite.

```mermaid
erDiagram
    CONVERSATIONS ||--o{ MESSAGES : contains
    DOCUMENTS {
        string id PK
        string filename
        int page_count
        int chunk_count
        int file_size_bytes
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
        datetime created_at
    }
```

---

## 4. CI/CD Pipeline Flow

Defined in `.github/workflows/ci-cd.yml`:

```mermaid
flowchart LR
    PR["Pull Request / Push to main"] --> BT["backend-test\n(Python 3.12 + pytest)"]
    PR --> FB["frontend-build\n(Node 20 + vite build)"]
    BT --> DP["docker-publish\n(push to main only → ghcr.io)"]
    FB --> DP
```

- **PRs & pushes**: run backend pytest suite and frontend production build in parallel.
- **`main` branch pushes**: build multi-stage Docker images for backend and frontend and publish them to GitHub Container Registry (`ghcr.io`).
