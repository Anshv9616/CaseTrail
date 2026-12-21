"""Deterministic token overlap ranking."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import POLICIES_PATH
from app.retrieval.corpus import MAX_PASSAGES, PolicyDocument, active_policies_at, format_passage

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
)


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer with simple stopword removal."""
    return [
        tok
        for tok in TOKEN_PATTERN.findall(text.lower())
        if len(tok) > 1 and tok not in STOPWORDS
    ]


def keyword_search_policies(
    query: str,
    cutoff: datetime,
    *,
    top_k: int = MAX_PASSAGES,
    policy_path: Path = POLICIES_PATH,
) -> list[dict[str, Any]]:
    """Deterministic token-overlap keyword search with stable tie breaking."""
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return []

    active = active_policies_at(cutoff, policy_path=policy_path)
    scored: list[tuple[int, float, str, str, PolicyDocument]] = []
    for doc in active:
        title_tokens = set(tokenize(doc.title))
        body_tokens = set(tokenize(doc.text))
        all_tokens = title_tokens | body_tokens
        overlap = len(query_tokens & all_tokens)
        if overlap == 0:
            continue
        # Slight boost for title hits, deterministic tie break on (policy_id, version).
        title_bonus = 0.25 * len(query_tokens & title_tokens)
        score = (overlap + title_bonus) / len(query_tokens)
        scored.append((overlap, score, doc.policy_id, doc.version, doc))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2], item[3]))
    return [format_passage(doc, score) for _, score, _, _, doc in scored[:top_k]]
