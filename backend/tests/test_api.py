import os
import tempfile

# Configure isolated temporary SQLite database and Demo Mode before importing app
_tmp_db = os.path.join(tempfile.gettempdir(), "studyrag_test.db")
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
    assert data["services"]["orchestrator"] == "langgraph"


def test_document_upload_chat_and_cleanup():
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
        assert doc["filename"] == "neural_notes.pdf"
        assert doc["page_count"] == 1
        assert doc["chunk_count"] >= 1
        doc_id = doc["id"]

        list_resp = client.get("/api/documents")
        assert list_resp.status_code == 200
        assert any(d["id"] == doc_id for d in list_resp.json())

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
        assert len(chat_data["assistant_message"]["citations"]) >= 1

        conv_resp = client.get(f"/api/conversations/{conv_id}")
        assert conv_resp.status_code == 200
        assert len(conv_resp.json()["messages"]) == 2

        del_doc = client.delete(f"/api/documents/{doc_id}")
        assert del_doc.status_code == 204

        del_conv = client.delete(f"/api/conversations/{conv_id}")
        assert del_conv.status_code == 204
