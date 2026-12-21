"""Load versioned policy documents and select the active corpus."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import field_validator

from app.config import POLICIES_PATH
from app.schemas import StrictModel, ensure_utc

MAX_PASSAGES = 3


class PolicyDocument(StrictModel):
    """Versioned synthetic policy note with UTC effective date."""

    policy_id: str
    version: str
    effective_date: datetime
    title: str
    text: str

    @field_validator("effective_date")
    @classmethod
    def validate_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


def load_policies(policy_path: Path = POLICIES_PATH) -> list[PolicyDocument]:
    """Load and validate all versioned policy documents from JSON."""
    raw = json.loads(policy_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Policies JSON must be a list.")
    return [PolicyDocument.model_validate(item) for item in raw]


def active_policies_at(
    cutoff: datetime,
    policy_path: Path = POLICIES_PATH,
) -> list[PolicyDocument]:
    """Return the latest active version of each policy_id at or before cutoff."""
    cutoff_utc = ensure_utc(cutoff)
    docs = load_policies(policy_path)
    latest_by_id: dict[str, PolicyDocument] = {}
    for doc in docs:
        if doc.effective_date <= cutoff_utc:
            existing = latest_by_id.get(doc.policy_id)
            if existing is None or (doc.effective_date, doc.version) > (
                existing.effective_date,
                existing.version,
            ):
                latest_by_id[doc.policy_id] = doc
    return sorted(latest_by_id.values(), key=lambda d: d.policy_id)


def format_passage(
    doc: PolicyDocument,
    score: float,
    *,
    added_by_rule_id: bool = False,
) -> dict[str, Any]:
    return {
        "policy_id": doc.policy_id,
        "version": doc.version,
        "effective_date": doc.effective_date.isoformat().replace("+00:00", "Z"),
        "title": doc.title,
        "text": doc.text,
        "score": round(float(score), 4),
        "added_by_rule_id": added_by_rule_id,
    }
