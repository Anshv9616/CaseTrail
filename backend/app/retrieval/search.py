"""Select a backend, record raw hits and include the decisive policy."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import POLICIES_PATH
from app.retrieval.corpus import MAX_PASSAGES, active_policies_at, format_passage
from app.retrieval.keyword import keyword_search_policies
from app.retrieval.pgvector import PgVectorPolicyAdapter


@dataclass
class RetrievalResult:
    """Output of policy retrieval, keeping raw hits separate from rule backfill."""

    passages: list[dict[str, Any]]
    backend_requested: str
    backend_used: str
    raw_hit_count: int
    raw_hit_policy_ids: list[str]
    added_by_rule_id: bool
    warning: str | None = None


def retrieve_policies(
    query: str,
    cutoff: datetime,
    *,
    required_policy_id: str | None = None,
    backend: str = "keyword",
    top_k: int = MAX_PASSAGES,
    policy_path: Path = POLICIES_PATH,
    pgvector_adapter: PgVectorPolicyAdapter | None = None,
) -> RetrievalResult:
    """Retrieve active policies and optionally backfill the decisive rule ID.

    Always records raw hits BEFORE adding a missing decisive policy so eval
    metrics remain honest.
    """
    requested = (backend or "keyword").strip().lower()
    used = "keyword"
    warning: str | None = None
    passages: list[dict[str, Any]] = []

    if requested == "pgvector":
        adapter = pgvector_adapter or PgVectorPolicyAdapter()
        try:
            passages = adapter.search(query, cutoff, top_k=top_k)
            active = {p.policy_id: p for p in active_policies_at(cutoff, policy_path)}
            for passage in passages:
                doc = active.get(passage["policy_id"])
                if doc is None or format_passage(doc, passage["score"]) != passage:
                    raise ValueError("Outdated policy seed.")
            used = "pgvector"
        except Exception as exc:  # noqa: BLE001 — safe fallback to local keyword mode
            warning = (
                f"Cohere/pgvector unavailable ({type(exc).__name__}). Check credentials and seed. "
                "CaseTrail fell back to local keyword search."
            )
            passages = keyword_search_policies(
                query, cutoff, top_k=top_k, policy_path=policy_path
            )
            used = "keyword"
    else:
        if requested != "keyword":
            warning = f"Unknown retrieval backend '{requested}'; using keyword search."
        passages = keyword_search_policies(
            query, cutoff, top_k=top_k, policy_path=policy_path
        )

    raw_hit_ids = [p["policy_id"] for p in passages]
    added_by_rule = False

    if required_policy_id and required_policy_id not in raw_hit_ids:
        active = {
            doc.policy_id: doc
            for doc in active_policies_at(cutoff, policy_path=policy_path)
        }
        if required_policy_id in active:
            passages.append(
                format_passage(
                    active[required_policy_id],
                    score=0.0,
                    added_by_rule_id=True,
                )
            )
            added_by_rule = True

    return RetrievalResult(
        passages=passages,
        backend_requested=requested,
        backend_used=used,
        raw_hit_count=len(raw_hit_ids),
        raw_hit_policy_ids=raw_hit_ids,
        added_by_rule_id=added_by_rule,
        warning=warning,
    )
