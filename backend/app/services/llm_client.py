import hashlib
import math
import re
from collections.abc import Iterator
from functools import lru_cache

from app.config import Settings, get_settings

SYSTEM_PROMPT = (
    "You are StudyRAG, a helpful study assistant that answers questions strictly using "
    "the provided PDF excerpts. Always cite sources inline using [filename, p. N]. "
    "If the excerpts do not contain the answer, say so clearly."
)

STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "what", "how", "why", "when", "where", "which", "who", "does", "did", "can",
    "about", "into", "your", "have", "has", "will", "would", "could", "should",
}


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def _local_embed(text: str, dims: int = 128) -> list[float]:
    """Deterministic signed feature-hashing embedding for offline local retrieval."""
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    for tok in tokens:
        if tok in STOP_WORDS:
            continue
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[idx] += sign
    return _normalize(vec)


def _content_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{2,}", text.lower()) if t not in STOP_WORDS}


class LLMClient:
    """Wrapper over Google Gemini API (google-genai) with local extractive synthesis fallback."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.demo = settings.effective_demo_mode
        self._client = None

        if not self.demo:
            from google import genai
            self._client = genai.Client(api_key=settings.gemini_api_key)

    def embed_texts(self, texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if not texts:
            return []
        if self.demo or self._client is None:
            return [_local_embed(t) for t in texts]

        from google.genai import types

        batch_size = 64
        all_embeddings: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = self._client.models.embed_content(
                model=self.settings.gemini_embedding_model,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type=task_type,
                    output_dimensionality=self.settings.embedding_dimensions,
                ),
            )
            all_embeddings.extend(_normalize(list(emb.values)) for emb in response.embeddings)
        return all_embeddings

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query], task_type="RETRIEVAL_QUERY")[0]

    def generate_answer(
        self,
        question: str,
        context: str,
        history: list[dict],
        citations: list[dict],
    ) -> str:
        if not context.strip() or not citations:
            return (
                "I couldn't find any relevant passages in the uploaded PDFs for that question. "
                "Try uploading a study-note PDF or rephrasing your query."
            )

        if self.demo or self._client is None:
            return self._local_synthesize(question, citations)

        history_text = "\n".join(
            f"{m['role'].capitalize()}: {m['content']}" for m in history[-6:]
        )
        prompt = (
            f"Conversation history:\n{history_text or '(none)'}\n\n"
            f"Retrieved PDF excerpts:\n{context}\n\n"
            f"Question: {question}\n"
            "Provide a clear, concise answer grounded in the excerpts with inline [filename, p. N] citations."
        )
        interaction = self._client.interactions.create(
            model=self.settings.gemini_model,
            input=prompt,
            system_instruction=SYSTEM_PROMPT,
            store=False,
        )
        return interaction.output_text or "No response generated."

    def stream_answer(
        self,
        question: str,
        context: str,
        history: list[dict],
        citations: list[dict],
    ) -> Iterator[str]:
        """Yield answer tokens progressively for SSE streaming."""
        full_text = self.generate_answer(question, context, history, citations)
        tokens = re.findall(r"\S+\s*|\n+", full_text)
        for token in tokens:
            yield token

    @staticmethod
    def _local_synthesize(question: str, citations: list[dict]) -> str:
        q_tokens = _content_tokens(question)
        scored_sentences: list[tuple[float, str, dict]] = []
        seen: set[str] = set()

        for rank, cit in enumerate(citations[:4]):
            raw_text = cit.get("full_text") or cit.get("snippet", "")
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_text) if s.strip()]
            for sent in sentences:
                norm_sent = sent.lower()
                if norm_sent in seen or len(sent) < 20:
                    continue
                seen.add(norm_sent)
                s_tokens = _content_tokens(sent)
                overlap = len(q_tokens & s_tokens) / max(len(q_tokens), 1)
                rank_bonus = 0.15 / (rank + 1)
                score = overlap + rank_bonus + (0.1 * float(cit.get("score", 0.0)))
                scored_sentences.append((score, sent, cit))

        scored_sentences.sort(key=lambda item: item[0], reverse=True)
        selected = scored_sentences[:3]

        if not selected:
            top = citations[0]
            return f"{top['snippet']} [{top['filename']}, p. {top['page']}]"

        if len(selected) == 1:
            _, sent, cit = selected[0]
            return f"{sent} [{cit['filename']}, p. {cit['page']}]"

        lines = [f"Based on your uploaded PDFs regarding **\"{question}\"**\n"]
        for _, sent, cit in selected:
            lines.append(f"- {sent} [{cit['filename']}, p. {cit['page']}]")
        return "\n".join(lines)


@lru_cache
def get_llm_client() -> LLMClient:
    return LLMClient(get_settings())
