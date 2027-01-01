import os
import tempfile

# Configure isolated temporary SQLite database and local RAG mode before importing app
_tmp_db = os.path.join(tempfile.gettempdir(), "studyrag_test_v2.db")
os.environ["DEMO_MODE"] = "true"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db}"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def _make_minimal_pdf(text: str) -> bytes:
    """Build a minimal valid single-page PDF containing extractable text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
        + stream
        + b"\nendstream endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(pdf)


def test_health_check():
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["mode"] == "demo"
    assert data["services"]["vector_store"] == "local-hybrid-rrf"
    assert data["services"]["orchestrator"] == "langgraph-conditional"


def test_document_chunks_rename_export_chat_and_stream():
    with TestClient(app) as client:
        pdf_bytes = _make_minimal_pdf(
            "Backpropagation computes gradients through neural networks using the chain rule."
        )
        upload_resp = client.post(
            "/api/documents/upload",
            files={"file": ("neural_notes.pdf", pdf_bytes, "application/pdf")},
        )
        assert upload_resp.status_code == 201
        doc = upload_resp.json()
        doc_id = doc["id"]
        assert doc["filename"] == "neural_notes.pdf"
        assert doc["chunk_count"] >= 1

        # Chunk inspector endpoint
        chunks_resp = client.get(f"/api/documents/{doc_id}/chunks")
        assert chunks_resp.status_code == 200
        chunks = chunks_resp.json()
        assert len(chunks) >= 1
        assert "Backpropagation" in chunks[0]["text"]

        # Standard chat endpoint with LangGraph trace
        chat_resp = client.post(
            "/api/chat",
            json={
                "message": "How does backpropagation compute gradients?",
                "document_ids": [doc_id],
            },
        )
        assert chat_resp.status_code == 200
        chat_data = chat_resp.json()
        conv_id = chat_data["conversation_id"]
        assert "neural_notes.pdf" in chat_data["assistant_message"]["content"]
        assert "rewrite_query" in chat_data["assistant_message"]["pipeline_steps"]
        assert "generate" in chat_data["assistant_message"]["pipeline_steps"]

        # Rename conversation
        rename_resp = client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "Neural Net Notes"},
        )
        assert rename_resp.status_code == 200
        assert rename_resp.json()["title"] == "Neural Net Notes"

        # Export Markdown
        export_resp = client.get(f"/api/conversations/{conv_id}/export")
        assert export_resp.status_code == 200
        assert "text/markdown" in export_resp.headers["content-type"]
        assert "# Neural Net Notes" in export_resp.text
        assert "neural_notes.pdf" in export_resp.text

        # SSE streaming endpoint
        stream_resp = client.post(
            "/api/chat/stream",
            json={
                "conversation_id": conv_id,
                "message": "What rule does it use?",
                "document_ids": [doc_id],
            },
        )
        assert stream_resp.status_code == 200
        assert "text/event-stream" in stream_resp.headers["content-type"]
        body = stream_resp.text
        assert "event: meta" in body
        assert "event: token" in body
        assert "event: done" in body

        # Cleanup
        assert client.delete(f"/api/documents/{doc_id}").status_code == 204
        assert client.delete(f"/api/conversations/{conv_id}").status_code == 204


def test_blank_pdf_returns_422():
    with TestClient(app) as client:
        blank_pdf = _make_minimal_pdf("")
        resp = client.post(
            "/api/documents/upload",
            files={"file": ("scanned_blank.pdf", blank_pdf, "application/pdf")},
        )
    assert resp.status_code == 422
    assert "No extractable text" in resp.json()["detail"]
