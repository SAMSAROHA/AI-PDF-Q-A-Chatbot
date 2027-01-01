from io import BytesIO
from pypdf import PdfReader


def _chunk_text(text: str, chunk_size: int = 800, chunk_overlap: int = 120) -> list[str]:
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(chunk_size - chunk_overlap, 1)
    while start < len(cleaned):
        end = start + chunk_size
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start += step
    return chunks


def extract_and_chunk_pdf(
    file_bytes: bytes,
    filename: str,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> tuple[int, list[dict]]:
    """Extract text page by page from a PDF and return (page_count, chunks)."""
    if not file_bytes:
        raise ValueError("Uploaded file is empty.")

    try:
        reader = PdfReader(BytesIO(file_bytes))
    except Exception as exc:
        raise ValueError(f"Invalid PDF file '{filename}': {exc}") from exc

    page_count = len(reader.pages)
    chunks: list[dict] = []
    chunk_index = 0

    for page_num, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        for chunk_text in _chunk_text(raw_text, chunk_size=chunk_size, chunk_overlap=chunk_overlap):
            chunks.append(
                {
                    "filename": filename,
                    "page": page_num,
                    "chunk_index": chunk_index,
                    "text": chunk_text,
                }
            )
            chunk_index += 1

    return page_count, chunks
