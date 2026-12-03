"""Application settings and deterministic engine configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Dict, List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


SOURCE_RELIABILITY_DEFAULTS: Dict[str, float] = {
    "official_doc": 0.95,
    "architecture_decision": 0.95,
    "commit": 0.90,
    "ticket": 0.85,
    "user_statement": 0.85,
    "chat": 0.75,
    "manual": 0.90,
    "unverified_rumor": 0.40,
}

CERTAINTY_MULTIPLIERS: Dict[str, float] = {
    "DEFINITE": 1.00,
    "PROBABLE": 0.75,
    "UNCERTAIN": 0.40,
}


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or `.env`."""

    app_name: str = "MemoryMesh"
    app_env: str = "development"
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./memorymesh.db"

    llm_provider: str = "auto"  # auto | gemini | fallback
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_backend: str = "sentence_transformers"

    supersede_confidence_threshold: float = Field(default=0.65, ge=0.0, le=1.0)
    reject_confidence_threshold: float = Field(default=0.30, ge=0.0, le=1.0)
    reject_source_reliability_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    semantic_candidate_threshold: float = Field(default=0.78, ge=0.0, le=1.0)

    # Hybrid retrieval ranking weights (documented and configurable)
    rank_weight_semantic: float = 0.22
    rank_weight_entity: float = 0.20
    rank_weight_attribute: float = 0.14
    rank_weight_context: float = 0.14
    rank_weight_temporal: float = 0.12
    rank_weight_confidence: float = 0.06
    rank_weight_verification: float = 0.05
    rank_weight_reliability: float = 0.04
    rank_weight_corroboration: float = 0.03

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Public-deployment safety controls (defaults preserve smooth local dev & test UX)
    admin_api_key: str = ""
    allow_destructive_demo_routes: bool = True
    public_demo_mode: bool = False
    trust_unauthenticated_source_types: bool = True
    llm_rate_limit_per_minute: int = Field(default=60, ge=0)

    model_config = SettingsConfigDict(
        env_file=(".env", str(_BACKEND_ENV_FILE)),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        """Parse comma-separated or JSON-array CORS origins into normalized URLs."""
        raw = self.cors_origins.strip()
        if not raw:
            return []
        if raw.startswith("["):
            import json

            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            except ValueError:
                pass
        return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]

    @property
    def resolved_llm_provider(self) -> str:
        """Determine the active LLM backend without failing when no key is set."""
        mode = self.llm_provider.strip().lower()
        if mode == "auto":
            return "gemini" if self.gemini_api_key.strip() else "fallback"
        return mode


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

