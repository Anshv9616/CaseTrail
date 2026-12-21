"""Retrieve policies, compose a report and reject invalid model output."""

from __future__ import annotations

import time
from typing import Any

from app.graph.reports import _allowed_report, _build_local_report, _validate_report
from app.graph.runtime import GraphRuntime
from app.graph.state import InvestigationState
from app.integrations.groq import compose_report_with_model
from app.retrieval import retrieve_policies


def retrieve_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    packet = deps.packet(state)
    assessment = state.get("policy_assessment") or {}
    rule_id = assessment.get("rule_id")
    reason = assessment.get("reason", "")
    query = f"{assessment.get('recommendation', '')} {reason}"
    ret = retrieve_policies(
        query,
        packet.cutoff,
        required_policy_id=rule_id,
        backend=state.get("retrieval_backend") or "keyword",
        top_k=3,
        policy_path=deps.policy_path,
        pgvector_adapter=deps.pgvector_adapter,
    )
    fallback_used = bool(state.get("fallback_used", False))
    fallback_reason = state.get("fallback_reason")
    if ret.warning:
        fallback_used = True
        fallback_reason = ret.warning

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace = list(state.get("trace") or [])
    trace.append(
        {
            "step": "retrieve",
            "tool": f"policy_search:{ret.backend_used}",
            "status": "fallback" if ret.warning else "ok",
            "evidence_id": ",".join(p["policy_id"] for p in ret.passages) or None,
            "timing_ms": elapsed_ms,
            "error": ret.warning,
        }
    )
    return {
        "guide_passages": ret.passages,
        "retrieval_used": ret.backend_used,
        "retrieval_meta": {
            "backend_requested": ret.backend_requested,
            "backend_used": ret.backend_used,
            "raw_hit_count": ret.raw_hit_count,
            "raw_hit_policy_ids": ret.raw_hit_policy_ids,
            "added_by_rule_id": ret.added_by_rule_id,
            "warning": ret.warning,
        },
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "trace": trace,
    }


def compose_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    requested_mode = (state.get("planner_mode") or "local").lower()
    report: dict[str, Any] | None = None
    fallback_used = bool(state.get("fallback_used", False))
    fallback_reason = state.get("fallback_reason")
    warning: str | None = None

    if requested_mode == "groq" or deps.llm_override is not None:
        llm, init_err = deps.resolve_llm(state)
        if llm is None:
            warning = init_err
        else:
            report, comp_err = compose_report_with_model(
                llm,
                case_id=state["case_id"],
                minute=state["minute"],
                policy_assessment=state.get("policy_assessment") or {},
                visible_identity=state.get("visible_identity"),
                collected_evidence=state.get("collected_evidence") or {},
                guide_passages=state.get("guide_passages") or [],
                allowed_report=_allowed_report(state),
            )
            warning = comp_err

    if report is None:
        report = _build_local_report(state)
        if warning:
            fallback_used = True
            fallback_reason = warning

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace = list(state.get("trace") or [])
    trace.append(
        {
            "step": "compose",
            "tool": f"report:{report.get('mode', 'local')}",
            "status": "fallback" if warning else "ok",
            "evidence_id": None,
            "timing_ms": elapsed_ms,
            "error": warning,
        }
    )
    return {
        "report": report,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "trace": trace,
    }


def validate_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    packet = deps.packet(state)
    report = dict(state.get("report") or {})
    warnings = _validate_report(
        report,
        case_id=state["case_id"],
        packet=packet,
        collected_evidence=state.get("collected_evidence") or {},
        visible_identity=state.get("visible_identity"),
        assessment=state.get("policy_assessment") or {},
        guide_passages=state.get("guide_passages") or [],
    )
    fallback_used = bool(state.get("fallback_used", False))
    fallback_reason = state.get("fallback_reason")

    if report.get("mode") == "groq":
        allowed = _allowed_report(state)
        if (report["short_summary"] not in allowed["summaries"]
                or report["proposed_next_step"] != allowed["proposed_next_step"]
                or report["unresolved_questions"] != allowed["unresolved_questions"]):
            warnings.append("Report wording does not match the verified policy assessment.")
    if warnings:
        report = _build_local_report(state)
        report["validation_fallback"] = True
        fallback_used = True
        fallback_reason = (
            "Report validation rejected unverified content. "
            "Using the local factual template."
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace = list(state.get("trace") or [])
    trace.append(
        {
            "step": "validate",
            "tool": "citation_validator",
            "status": "fallback" if warnings else "ok",
            "evidence_id": ",".join(report.get("evidence_refs") or []) or None,
            "timing_ms": elapsed_ms,
            "error": "; ".join(warnings) if warnings else None,
        }
    )
    return {
        "report": report,
        "validation_warnings": warnings,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "workflow_status": "awaiting_review",
        "trace": trace,
    }
