"""Pause for review and persist one human decision."""

from __future__ import annotations

import time
from typing import Any

from langgraph.types import interrupt

from app.graph.state import InvestigationState, VALID_DECISIONS
from app.storage.investigations import DuplicateReviewError, InvestigationStore, utc_now_iso


def review_node(state: InvestigationState) -> dict[str, Any]:
    """Pause graph execution using LangGraph interrupt() until a human decides."""
    resume_payload = interrupt(
        {
            "run_id": state["run_id"],
            "case_id": state["case_id"],
            "minute": state["minute"],
            "proposed_recommendation": state.get("policy_verdict"),
            "proposed_rule_id": state.get("policy_rule_id"),
            "report": state.get("report"),
        }
    )
    decision = str(resume_payload.get("decision", "")).strip().upper()
    note = str(resume_payload.get("note", "")).strip()
    proposal = str(state.get("policy_verdict") or "WAIT")
    if decision not in VALID_DECISIONS:
        raise ValueError(f"Invalid review decision '{decision}'.")
    if decision != proposal and not note:
        raise ValueError("A reason note is required when overriding the proposal.")

    return {
        "human_decision": {
            "run_id": state["run_id"],
            "original_proposal": proposal,
            "original_rule_id": str(state.get("policy_rule_id") or "P4"),
            "decision": decision,
            "note": note,
            "is_override": decision != proposal,
            "reviewed_at": utc_now_iso(),
        }
    }


def finalise_node(state: InvestigationState, *, store: InvestigationStore | None) -> dict[str, Any]:
    """Idempotent post-interrupt write into InvestigationStore."""
    started = time.perf_counter()
    human = dict(state.get("human_decision") or {})
    if store is not None and human:
        existing = store.get_review(state["run_id"])
        if existing is None:
            try:
                human = store.record_review_once(
                    run_id=state["run_id"],
                    original_proposal=human["original_proposal"],
                    original_rule_id=human["original_rule_id"],
                    decision=human["decision"],
                    note=human["note"],
                    reviewed_at=human.get("reviewed_at"),
                )
            except DuplicateReviewError:
                human = store.get_review(state["run_id"]) or human
        else:
            human = existing

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace = list(state.get("trace") or [])
    trace.append(
        {
            "step": "finalise",
            "tool": None,
            "status": "completed",
            "evidence_id": None,
            "timing_ms": elapsed_ms,
            "error": None,
        }
    )
    return {
        "human_decision": human,
        "workflow_status": "completed",
        "trace": trace,
    }
