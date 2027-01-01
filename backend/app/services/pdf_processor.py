import re
from io import BytesIO

from pypdf import PdfReader

MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB


def _split_long_segment(segment: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Slice a single over-long segment into overlapping windows."""
    if len(segment) <= chunk_size:
        return [segment]
    pieces: list[str] = []
    step = max(chunk_size - chunk_overlap, 1)
    start = 0
    while start < len(segment):
        end = start + chunk_size
        piece = segment[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(segment):
            break
        start += step
    return pieces


def _chunk_text(text: str, chunk_size: int = 800, chunk_overlap: int = 120) -> list[str]:
    """Paragraph- and sentence-aware semantic chunking with overlap."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n{2,}", normalized)]
    units: list[str] = []
    for para in paragraphs:
        if not para:
            continue
        if len(para) <= chunk_size:
            units.append(para)
        else:
            sentences = re.split(r"(?<=[.!?])\s+", para)
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                units.extend(_split_long_segment(sent, chunk_size, chunk_overlap))

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current} {unit}".strip() if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            if current:
                chunks.append(current)
                overlap_tail = current[-chunk_overlap:].lstrip() if chunk_overlap > 0 else ""
                current = f"{overlap_tail} {unit}".strip() if overlap_tail else unit
                if len(current) > chunk_size:
                    sliced = _split_long_segment(current, chunk_size, chunk_overlap)
                    chunks.extend(sliced[:-1])
                    current = sliced[-1] if sliced else ""
            else:
                chunks.append(unit)
                current = ""

    if current:
        chunks.append(current)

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
    if len(file_bytes) > MAX_PDF_BYTES:
        raise ValueError(
            f"File '{filename}' exceeds the maximum allowed size of {MAX_PDF_BYTES // (1024 * 1024)} MB."
        )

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
