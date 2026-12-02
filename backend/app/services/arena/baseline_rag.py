"""Fair conventional append-only vector RAG baseline using the same embeddings and LLM when available."""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, List, Optional, Tuple

from app.core.config import Settings
from app.core.enums import SourceType
from app.schemas.arena import BaselineRetrievedChunk
from app.services.retrieval.embedder import Embedder, cosine_similarity

logger = logging.getLogger(__name__)


@dataclass
class _StoredChunk:
    chunk_index: int
    text: str
    source_type: SourceType
    source_name: str
    reported_at: Optional[datetime]
    embedding: List[float]


RAG_SYSTEM_PROMPT = """You are a standard Retrieval-Augmented Generation (RAG) assistant.
Answer the user's question concisely using ONLY the retrieved document chunks provided below.
Pay careful attention to dates (reported_at and dates inside text), source_type, and conflicting statements across chunks.
Do not invent information outside the chunks. If the chunks do not contain enough evidence, say so clearly.
Cite supporting chunks as [Chunk N]."""


class VectorRAGBaseline:
    """
    Conventional append-only vector RAG baseline:
    - Stores every incoming statement verbatim without conflict resolution, schema normalization,
      reliability gating, or bi-temporal state transitions.
    - Retrieves top-k chunks strictly by dense cosine similarity using the shared Embedder.
    - Synthesizes answer with the same Gemini model if available, or fair extractive synthesis.
    """

    def __init__(
        self,
        embedder: Embedder,
        settings: Settings,
        gemini_client: Optional[Any] = None,
    ) -> None:
        self._embedder = embedder
        self._settings = settings
        self._gemini_client = gemini_client
        self._chunks: List[_StoredChunk] = []

    def ingest_statement(
        self,
        text: str,
        source_type: SourceType,
        source_name: str,
        reported_at: Optional[datetime],
    ) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        embedding = self._embedder.embed(cleaned)
        self._chunks.append(
            _StoredChunk(
                chunk_index=len(self._chunks) + 1,
                text=cleaned,
                source_type=source_type,
                source_name=source_name,
                reported_at=reported_at,
                embedding=embedding,
            )
        )

    def retrieve(self, question: str, top_k: int = 4) -> List[BaselineRetrievedChunk]:
        if not self._chunks:
            return []
        q_emb = self._embedder.embed(question)
        scored: List[Tuple[float, _StoredChunk]] = []
        for ch in self._chunks:
            sim = cosine_similarity(q_emb, ch.embedding)
            scored.append((sim, ch))

        # Standard vector search orders descending by cosine similarity (tie-break by chunk order)
        scored.sort(key=lambda pair: (pair[0], pair[1].chunk_index), reverse=True)
        return [
            BaselineRetrievedChunk(
                chunk_index=ch.chunk_index,
                text=ch.text,
                source_type=ch.source_type,
                source_name=ch.source_name,
                reported_at=ch.reported_at,
                similarity_score=round(sim, 4),
            )
            for sim, ch in scored[:top_k]
        ]

    def answer_question(
        self,
        question: str,
        top_k: int = 4,
    ) -> Tuple[str, str, List[BaselineRetrievedChunk]]:
        retrieved = self.retrieve(question=question, top_k=top_k)
        if not retrieved:
            return "No documents were ingested in the vector store.", "extractive", []

        if self._settings.resolved_llm_provider == "gemini":
            gemini_ans = self._try_gemini_rag(question, retrieved)
            if gemini_ans is not None:
                return gemini_ans, "gemini", retrieved

        answer = self._extractive_rag_answer(question, retrieved)
        return answer, "extractive", retrieved

    def _try_gemini_rag(
        self,
        question: str,
        retrieved: List[BaselineRetrievedChunk],
    ) -> Optional[str]:
        try:
            from google import genai
            from google.genai import types

            client = self._gemini_client or genai.Client(api_key=self._settings.gemini_api_key)
            context_blocks = [
                {
                    "chunk": c.chunk_index,
                    "source_type": c.source_type.value,
                    "source_name": c.source_name,
                    "reported_at": c.reported_at.isoformat() if c.reported_at else None,
                    "similarity": c.similarity_score,
                    "text": c.text,
                }
                for c in retrieved
            ]
            prompt = (
                f"Question: {question}\n\n"
                f"Retrieved Context Chunks:\n{json.dumps(context_blocks, indent=2)}"
            )
            resp = client.models.generate_content(
                model=self._settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=RAG_SYSTEM_PROMPT,
                    temperature=0.0,
                ),
            )
            txt = getattr(resp, "text", None)
            if txt and isinstance(txt, str) and txt.strip():
                return txt.strip()
        except Exception as exc:
            logger.warning("Gemini RAG baseline failed (%s); using extractive RAG.", exc)
        return None

    @staticmethod
    def _extractive_rag_answer(
        question: str,
        retrieved: List[BaselineRetrievedChunk],
    ) -> str:
        """
        Fair deterministic extractive RAG synthesis over top-k dense matches.
        Combines top matching chunks above a loose similarity floor without
        conflict resolution, reliability filtering, or temporal interval math.
        """
        relevant = [c for c in retrieved if c.similarity_score >= 0.20]
        if not relevant:
            return (
                f"Insufficient relevant evidence in retrieved chunks (top similarity={retrieved[0].similarity_score:.2f})."
            )

        q_tokens = {
            tok
            for tok in re.findall(r"[a-z0-9_.]+", question.lower())
            if len(tok) > 2
        }

        def _sentence_score(chunk: BaselineRetrievedChunk, sentence: str) -> float:
            s_tokens = set(re.findall(r"[a-z0-9_.]+", sentence.lower()))
            overlap = len(q_tokens & s_tokens) / max(1, len(q_tokens))
            return chunk.similarity_score + 0.25 * overlap

        # Select the best matching chunk(s) directly from retrieved top-k
        top = relevant[0]
        best_sentences: List[Tuple[float, int, str]] = []
        for ch in relevant[:3]:
            for sent in re.split(r"(?<=[.!?])\s+", ch.text.strip()):
                if sent.strip():
                    best_sentences.append((_sentence_score(ch, sent), ch.chunk_index, sent.strip()))

        best_sentences.sort(key=lambda item: item[0], reverse=True)
        lead_score, lead_idx, lead_sent = best_sentences[0] if best_sentences else (top.similarity_score, top.chunk_index, top.text)

        supporting = [
            f"[Chunk {c.chunk_index}] (sim={c.similarity_score:.2f}, {c.source_name}): \"{c.text}\""
            for c in relevant[:2]
            if c.chunk_index != lead_idx
        ]
        sup_suffix = (" Additional retrieved context: " + " | ".join(supporting)) if supporting else ""
        return f"Based on top vector match [Chunk {lead_idx}] (sim={lead_score:.2f}): \"{lead_sent}\"{sup_suffix}"

