"""Validate investigation and human review request bodies."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings


class StartInvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    minute: int = Field(strict=True, ge=0, le=240)
    planner_mode: Literal["local", "groq"] = Field(default_factory=lambda: get_settings().planner_mode)
    retrieval_backend: Literal["keyword", "pgvector"] = Field(default_factory=lambda: get_settings().retrieval_backend)


class SubmitReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["ROUTINE", "ESCALATE", "WAIT"]
    note: str = Field(default="", max_length=500)
