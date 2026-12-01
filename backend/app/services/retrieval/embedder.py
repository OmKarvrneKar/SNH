"""Embedding provider (SentenceTransformer all-MiniLM-L6-v2 with deterministic hash fallback)."""

import hashlib
import logging
import math
import re
from functools import lru_cache
from typing import List, Optional

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384


def cosine_similarity(vec_a: Optional[List[float]], vec_b: Optional[List[float]]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return round(max(-1.0, min(1.0, dot / (norm_a * norm_b))), 4)


def _deterministic_hash_embed(text: str, dim: int = EMBEDDING_DIM) -> List[float]:
    """Lightweight deterministic trigram + word feature embedding for fast unit tests or offline fallback."""
    vec = [0.0] * dim
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    if not cleaned:
        return vec

    tokens = re.findall(r"[a-z0-9_.]+", cleaned)
    features: List[str] = []
    for tok in tokens:
        features.append(f"w:{tok}")
        padded = f"^{tok}$"
        for i in range(max(1, len(padded) - 2)):
            features.append(f"g:{padded[i:i+3]}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] % 2 == 0) else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [round(v / norm, 6) for v in vec]


@lru_cache(maxsize=2)
def _load_sentence_transformer(model_name: str):
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    try:
        local_path = snapshot_download(repo_id=model_name, local_files_only=True)
        return SentenceTransformer(local_path)
    except Exception:
        # Handle default sentence-transformers/ repo prefix when short alias like 'all-MiniLM-L6-v2' is used
        if "/" not in model_name:
            try:
                local_path = snapshot_download(
                    repo_id=f"sentence-transformers/{model_name}",
                    local_files_only=True,
                )
                return SentenceTransformer(local_path)
            except Exception:
                pass
        return SentenceTransformer(model_name)


class Embedder:
    """Computes dense embeddings via all-MiniLM-L6-v2 or deterministic hash backend."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2", backend: str = "sentence_transformers") -> None:
        self.model_name = model_name
        self.backend = backend.strip().lower()

    @classmethod
    def from_settings(cls, settings: Optional[Settings] = None) -> "Embedder":
        cfg = settings or get_settings()
        return cls(model_name=cfg.embedding_model, backend=cfg.embedding_backend)

    def embed(self, text: str) -> List[float]:
        """Encode text into a normalized embedding vector."""
        if self.backend == "hash":
            return _deterministic_hash_embed(text)

        try:
            model = _load_sentence_transformer(self.model_name)
            encoded = model.encode(text, normalize_embeddings=True)
            return [float(x) for x in encoded.tolist()]
        except Exception as exc:
            logger.warning("SentenceTransformer '%s' unavailable (%s); falling back to hash embedder.", self.model_name, exc)
            return _deterministic_hash_embed(text)

