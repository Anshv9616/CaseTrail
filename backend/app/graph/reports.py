"""Render deterministic reports and verify citations."""

from __future__ import annotations

from typing import Any

from app.graph.state import InvestigationState
from app.schemas import ReplayPacket


def _build_local_report(state: InvestigationState) -> dict[str, Any]:
    assessment = state.get("policy_assessment") or {}
    rec = assessment.get("recommendation", "WAIT")
    rule_id = assessment.get("rule_id", "P4")
    reason = assessment.get("reason", "Insufficient evidence available.")
    evidence_ids = list(assessment.get("evidence_ids") or [])
    missing = list(assessment.get("missing_evidence") or [])
    passages = state.get("guide_passages") or []
    policy_refs = [rule_id]
    for p in passages:
        pid = p.get("policy_id")
        if pid and pid not in policy_refs:
            policy_refs.append(pid)

    unresolved: list[str] = []
    if missing:
        unresolved.append(
            f"Missing required evidence source(s): {', '.join(missing)}."
        )
    if state.get("minute", 0) < 12 and rec == "WAIT":
        unresolved.append(
            f"Observation window (+{state.get('minute', 0)}m) is still under 12 minutes."
        )
    if not unresolved:
        unresolved.append("No unresolved evidence gaps for the active policy rule.")

    next_step_map = {
        "ESCALATE": "Escalate for human security analyst triage and containment decision.",
        "WAIT": "Keep monitoring until the 12-minute window closes or missing records arrive.",
        "ROUTINE": "Close as routine after human reviewer confirmation.",
    }
    short_summary = (
        f"Case {state['case_id']} at minute +{state['minute']:02d}: "
        f"policy rule {rule_id} recommends {rec}. {reason}"
    )
    return {
        "short_summary": short_summary,
        "evidence_refs": evidence_ids,
        "policy_refs": policy_refs,
        "unresolved_questions": unresolved,
        "proposed_next_step": next_step_map.get(rec, "Await human analyst review."),
        "mode": "local",
    }


def _allowed_report(state: InvestigationState) -> dict[str, Any]:
    """Let the model choose phrasing and citations without inventing facts."""
    local = _build_local_report(state)
    assessment = state["policy_assessment"]
    return {
        "summaries": [
            local["short_summary"],
            f"{assessment['recommendation']} ({assessment['rule_id']}). {assessment['reason']}",
        ],
        "unresolved_questions": local["unresolved_questions"],
        "proposed_next_step": local["proposed_next_step"],
    }


def _validate_report(
    report: dict[str, Any],
    *,
    case_id: str,
    packet: ReplayPacket,
    collected_evidence: dict[str, dict[str, Any]],
    visible_identity: dict[str, Any] | None,
    assessment: dict[str, Any],
    guide_passages: list[dict[str, Any]],
) -> list[str]:
    """Validate every evidence and policy reference against the active snapshot."""
    warnings: list[str] = []
    allowed_evidence_ids: set[str] = set()
    if visible_identity and visible_identity.get("event_id"):
        allowed_evidence_ids.add(str(visible_identity["event_id"]))
    for item in collected_evidence.values():
        if item.get("event_id"):
            allowed_evidence_ids.add(str(item["event_id"]))

    snapshot_ids = {ev.event_id for ev in packet.visible_events}
    allowed_policy_ids = {str(p.get("policy_id")) for p in guide_passages if p.get("policy_id")}
    decisive_rule = str(assessment.get("rule_id", ""))
    decisive_evidence = [str(x) for x in (assessment.get("evidence_ids") or [])]

    refs = report.get("evidence_refs") or []
    for ref in refs:
        if not ref.startswith(f"{case_id}-"):
            warnings.append("Rejected cross-case evidence reference.")
        elif ref not in snapshot_ids:
            warnings.append("Rejected unknown or future evidence reference.")
        elif ref not in allowed_evidence_ids:
            warnings.append("Rejected uncollected evidence reference.")

    for req_id in decisive_evidence:
        if req_id not in refs:
            warnings.append(f"Report missing decisive evidence reference '{req_id}'.")

    policy_refs = report.get("policy_refs") or []
    for pref in policy_refs:
        if pref not in allowed_policy_ids:
            warnings.append("Rejected unknown or inactive policy reference.")

    if decisive_rule and decisive_rule not in policy_refs:
        warnings.append(f"Report missing decisive policy rule '{decisive_rule}'.")

    return warnings
