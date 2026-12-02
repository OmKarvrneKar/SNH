"""Shared pytest fixtures ensuring deterministic offline unit-test execution."""

import pytest

from app.core.config import get_settings
from app.core.security import reset_rate_limiter


@pytest.fixture(autouse=True)
def _force_deterministic_llm_in_unit_tests(monkeypatch):
    """Keep pytest deterministic and avoid consuming live Gemini API quota during unit runs."""
    monkeypatch.setenv("LLM_PROVIDER", "fallback")
    get_settings.cache_clear()
    reset_rate_limiter()
    yield
    get_settings.cache_clear()
    reset_rate_limiter()

