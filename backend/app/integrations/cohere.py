"""Cohere Embed v2. Only policy text and policy search queries go to Cohere."""

from __future__ import annotations

import math
import os
from typing import Literal

import httpx

from app.config import DEFAULT_EMBEDDING_MODEL, EXPECTED_EMBEDDING_DIM


def vector_literal(values: list[float]) -> str:
    """Validate before sending a parameterized vector literal to PostgreSQL."""
    if not isinstance(values, list) or len(values) != EXPECTED_EMBEDDING_DIM:
        raise ValueError("Unexpected Cohere embedding dimension.")
    if not all(type(x) in (int, float) and math.isfinite(x) for x in values) or not any(values):
        raise ValueError("Invalid embedding for cosine search.")
    return "[" + ",".join(format(x, ".9g") for x in values) + "]"


def embed_texts(
    texts: list[str], input_type: Literal["search_document", "search_query"]
) -> list[str]:
    key = os.getenv("COHERE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("COHERE_API_KEY is missing.")
    if not 1 <= len(texts) <= 96 or any(not t.strip() for t in texts):
        raise ValueError("Expected a batch of 1 to 96 nonempty texts.")
    response = httpx.post(
        "https://api.cohere.com/v2/embed",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": DEFAULT_EMBEDDING_MODEL,
            "input_type": input_type,
            "texts": texts,
            "embedding_types": ["float"],
            "output_dimension": EXPECTED_EMBEDDING_DIM,
        },
        timeout=8.0,
    )
    response.raise_for_status()
    vectors = response.json()["embeddings"]["float"]
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ValueError("Cohere returned the wrong batch size.")
    return [vector_literal(v) for v in vectors]
