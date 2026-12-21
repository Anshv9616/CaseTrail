"""Evaluate raw retrieval results against the synthetic query set."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import POLICIES_PATH, RETRIEVAL_EVAL_PATH
from app.retrieval.search import retrieve_policies
from app.schemas import ensure_utc


def evaluate_retrieval(
    eval_path: Path | None = None,
    cutoff_iso: str = "2026-01-01T09:12:00Z",
    policy_path: Path = POLICIES_PATH,
    *,
    backend: str = "keyword",
) -> dict[str, Any]:
    """Run the 10 hand-written query-to-policy expectations and report raw hits."""
    if eval_path is None:
        eval_path = RETRIEVAL_EVAL_PATH
    items = json.loads(eval_path.read_text(encoding="utf-8"))
    cutoff = ensure_utc(datetime.fromisoformat(cutoff_iso.replace("Z", "+00:00")))

    rows: list[dict[str, Any]] = []
    top1_hits = 0
    top3_hits = 0
    for item in items:
        res = retrieve_policies(
            item["query"],
            cutoff,
            required_policy_id=None,
            backend=backend,
            top_k=3,
            policy_path=policy_path,
        )
        if res.backend_used != backend:
            raise RuntimeError(res.warning or "Retrieval backend unavailable.")
        expected = item["expected_policy_id"]
        got = res.raw_hit_policy_ids
        hit1 = bool(got) and got[0] == expected
        hit3 = expected in got
        top1_hits += int(hit1)
        top3_hits += int(hit3)
        rows.append(
            {
                "id": item["id"],
                "query": item["query"],
                "expected": expected,
                "got": got,
                "top1_hit": hit1,
                "top3_hit": hit3,
            }
        )

    return {
        "total": len(items),
        "top1_hits": top1_hits,
        "top3_hits": top3_hits,
        "results": rows,
    }


def evaluate_keyword_retrieval(
    eval_path: Path | None = None,
    cutoff_iso: str = "2026-01-01T09:12:00Z",
    policy_path: Path = POLICIES_PATH,
) -> dict[str, Any]:
    return evaluate_retrieval(eval_path, cutoff_iso, policy_path, backend="keyword")
