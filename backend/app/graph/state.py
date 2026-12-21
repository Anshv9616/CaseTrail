"""Serializable graph state and execution limits."""

from __future__ import annotations

from typing import Any, TypedDict


MAX_LOOKUP_BUDGET = 4
RECURSION_LIMIT = 25
VALID_DECISIONS = frozenset({"ROUTINE", "ESCALATE", "WAIT"})


class InvestigationState(TypedDict, total=False):
    """Serializable LangGraph state. Never holds the full unfiltered case."""

    run_id: str
    case_id: str
    minute: int
    cutoff: str
    planner_mode: str
    planner_used: str
    retrieval_backend: str
    retrieval_used: str
    visible_identity: dict[str, Any] | None
    collected_evidence: dict[str, dict[str, Any]]
    attempted_tools: list[str]
    selected_action: str | None
    remaining_budget: int
    tool_failures: list[str]
    similar_cases_context: list[dict[str, Any]]
    trace: list[dict[str, Any]]
    policy_assessment: dict[str, Any] | None
    policy_verdict: str | None
    policy_rule_id: str | None
    reasons: list[str]
    guide_passages: list[dict[str, Any]]
    retrieval_meta: dict[str, Any] | None
    report: dict[str, Any] | None
    validation_warnings: list[str]
    human_decision: dict[str, Any] | None
    fallback_used: bool
    fallback_reason: str | None
    workflow_status: str
