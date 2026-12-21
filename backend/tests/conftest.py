"""Offline by default, even with a developer's .env present."""
import pytest


@pytest.fixture(autouse=True)
def offline_defaults(monkeypatch):
    for key in ("DATABASE_URL", "COHERE_API_KEY", "GROQ_API_KEY", "GROQ_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PLANNER_MODE", "local")
    monkeypatch.setenv("RETRIEVAL_BACKEND", "keyword")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
