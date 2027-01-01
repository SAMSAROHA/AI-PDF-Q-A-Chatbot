import hashlib
import math
import re
from functools import lru_cache

from app.config import Settings, get_settings

SYSTEM_PROMPT = (
    "You are StudyRAG, a helpful study assistant that answers questions strictly using "
    "the provided PDF excerpts. Always cite sources inline using [filename, p. N]. "
    "If the excerpts do not contain the answer, say so clearly."
)


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def _demo_embed(text: str, dims: int = 64) -> list[float]:
    """Deterministic lightweight bag-of-words hash embedding for Demo Mode."""
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[idx] += sign
    return _normalize(vec)


class LLMClient:
    """Wrapper over Google Gemini API (google-genai) with Demo Mode fallback."""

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
            return [_demo_embed(t) for t in texts]

        from google.genai import types
        response = self._client.models.embed_content(
            model=self.settings.gemini_embedding_model,
            contents=texts,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=self.settings.embedding_dimensions,
            ),
        )
        return [_normalize(list(emb.values)) for emb in response.embeddings]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query], task_type="RETRIEVAL_QUERY")[0]

    def generate_answer(
        self,
        question: str,
        context: str,
        history: list[dict],
        citations: list[dict],
    ) -> str:
        if not context.strip():
            return (
                "I couldn't find any relevant passages in the uploaded PDFs for that question. "
                "Try uploading a study-note PDF or rephrasing your query."
            )

        if self.demo or self._client is None:
            return self._demo_synthesize(question, citations)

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

    @staticmethod
    def _demo_synthesize(question: str, citations: list[dict]) -> str:
        top = citations[:3]
        lines = [
            f"Based on your uploaded study materials, here is what I found for **\"{question}\"** *(Demo Mode — extractive synthesis)*:\n"
        ]
        for cit in top:
            lines.append(f"- {cit['snippet']} **[{cit['filename']}, p. {cit['page']}]**")
        lines.append(
            "\n> Connect a live `GEMINI_API_KEY` with `DEMO_MODE=false` to replace this extractive summary with full Gemini (`gemini-helium`) synthesis."
        )
        return "\n".join(lines)


@lru_cache
def get_llm_client() -> LLMClient:
    return LLMClient(get_settings())
