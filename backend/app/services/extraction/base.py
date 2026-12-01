"""Abstract extraction provider protocol and structured errors."""

from typing import Dict, Optional, Protocol

from app.schemas.memory import ExtractionBatch


class ExtractionError(RuntimeError):
    """Raised when an extraction provider fails or returns invalid structured output."""


class ExtractionProvider(Protocol):
    """Contract implemented by LLM and deterministic fallback extractors."""

    provider_name: str

    def extract_claims(
        self,
        text: str,
        context_hint: Optional[Dict[str, str]] = None,
    ) -> ExtractionBatch:
        """Extract atomic structured facts from raw natural language."""
        ...

