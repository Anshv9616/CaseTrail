"""Collect authorized evidence and apply the case policy."""

from __future__ import annotations

import time
from typing import Any, Literal

from app.cases import evaluate_policy_from_events
from app.graph.planner import plan_next_action_local, plan_next_action_with_model
from app.graph.runtime import GraphRuntime
from app.graph.state import InvestigationState, MAX_LOOKUP_BUDGET
from app.schemas import Event, ReplayPacket


def _serialize_event(event: Event) -> dict[str, Any]:
    return {
        "case_id": event.case_id,
        "event_id": event.event_id,
        "observed_at": event.observed_at.isoformat().replace("+00:00", "Z"),
        "source": event.source,
        "data": event.details.model_dump(exclude={"source"}, exclude_none=True),
    }


def _reconstruct_events(
    packet: ReplayPacket,
    collected_evidence: dict[str, dict[str, Any]],
    visible_identity: dict[str, Any] | None,
) -> list[Event]:
    """Rehydrate ONLY the Event objects that were actually obtained by nodes/tools."""
    allowed_ids: set[str] = set()
    if visible_identity and visible_identity.get("event_id"):
        allowed_ids.add(str(visible_identity["event_id"]))
    for record in collected_evidence.values():
        if record.get("event_id"):
            allowed_ids.add(str(record["event_id"]))
    return [ev for ev in packet.visible_events if ev.event_id in allowed_ids]


def initialise_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    packet = deps.packet(state)
    identity_events = [ev for ev in packet.visible_events if ev.source == "identity"]
    visible_identity = (
        _serialize_event(identity_events[-1]) if identity_events else None
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace_entry = {
        "step": "initialise",
        "tool": None,
        "status": "ok",
        "evidence_id": visible_identity["event_id"] if visible_identity else None,
        "timing_ms": elapsed_ms,
        "error": None,
    }
    return {
        "cutoff": packet.cutoff.isoformat().replace("+00:00", "Z"),
        "planner_mode": (state.get("planner_mode") or "local").lower(),
        "planner_used": "local",
        "retrieval_backend": (state.get("retrieval_backend") or "keyword").lower(),
        "retrieval_used": "keyword",
        "visible_identity": visible_identity,
        "collected_evidence": {},
        "attempted_tools": [],
        "selected_action": None,
        "remaining_budget": MAX_LOOKUP_BUDGET,
        "tool_failures": [],
        "similar_cases_context": [],
        "trace": [trace_entry],
        "policy_assessment": None,
        "policy_verdict": None,
        "policy_rule_id": None,
        "reasons": [],
        "guide_passages": [],
        "retrieval_meta": None,
        "report": None,
        "validation_warnings": [],
        "human_decision": None,
        "fallback_used": False,
        "fallback_reason": None,
        "workflow_status": "running",
    }


def plan_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    requested_mode = (state.get("planner_mode") or "local").lower()
    remaining = int(state.get("remaining_budget", 0))
    attempted = list(state.get("attempted_tools") or [])
    collected = dict(state.get("collected_evidence") or {})
    visible_identity = state.get("visible_identity")
    fallback_used = bool(state.get("fallback_used", False))
    fallback_reason = state.get("fallback_reason")
    planner_used = "local"
    warning: str | None = None

    if remaining <= 0:
        planner_used = state.get("planner_used", "local")
        action = "stop"
    elif requested_mode == "groq" or deps.llm_override is not None:
        llm, init_err = deps.resolve_llm(state)
        if llm is None:
            action = plan_next_action_local(
                visible_identity, collected, attempted, remaining
            )
            fallback_used = True
            fallback_reason = init_err
            warning = init_err
        else:
            _, tool_map = deps.packet_and_tools(state)
            action, used_fb, fb_msg = plan_next_action_with_model(
                llm,
                list(tool_map.values()),
                visible_identity=visible_identity,
                collected_evidence=collected,
                attempted_tools=attempted,
                remaining_budget=remaining,
            )
            if used_fb:
                fallback_used = True
                fallback_reason = fb_msg or fallback_reason
                warning = fb_msg
                planner_used = "local"
            else:
                planner_used = "groq" if requested_mode == "groq" else "model_test"
    else:
        if requested_mode != "local":
            warning = f"Unknown planner mode '{requested_mode}'; using local planner."
            fallback_used = True
            fallback_reason = warning
        action = plan_next_action_local(
            visible_identity, collected, attempted, remaining
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace = list(state.get("trace") or [])
    trace.append(
        {
            "step": "plan",
            "tool": action,
            "status": "fallback" if warning else "ok",
            "evidence_id": None,
            "timing_ms": elapsed_ms,
            "error": warning,
        }
    )
    return {
        "selected_action": action,
        "planner_used": planner_used,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "trace": trace,
    }


def route_after_plan(state: InvestigationState) -> Literal["lookup", "assess"]:
    action = state.get("selected_action")
    if action and action != "stop" and int(state.get("remaining_budget", 0)) > 0:
        return "lookup"
    return "assess"


def lookup_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    action = str(state.get("selected_action") or "")
    attempted = list(state.get("attempted_tools") or [])
    collected = dict(state.get("collected_evidence") or {})
    similar_ctx = list(state.get("similar_cases_context") or [])
    failures = list(state.get("tool_failures") or [])
    trace = list(state.get("trace") or [])
    remaining = max(0, int(state.get("remaining_budget", 0)) - 1)

    if action not in attempted:
        attempted.append(action)

    evidence_id: str | None = None
    status = "ok"
    error_msg: str | None = None

    try:
        _, tool_map = deps.packet_and_tools(state)
        tool_obj = tool_map.get(action)
        if tool_obj is None:
            raise ValueError(f"Tool '{action}' is not allowed.")
        result = tool_obj.invoke({})
        if action == "similar_cases":
            similar_ctx = list(result.get("cases") or [])
            status = str(result.get("status", "UNKNOWN")).lower()
        else:
            src = str(result.get("source") or "")
            if result.get("status") == "FOUND" and src:
                collected[src] = {
                    "case_id": state["case_id"],
                    "event_id": result["event_id"],
                    "observed_at": result["observed_at"],
                    "source": src,
                    "data": result["data"],
                }
                evidence_id = str(result["event_id"])
                status = "found"
            else:
                status = "unknown"
    except Exception as exc:  # noqa: BLE001 — record failure and move on safely
        status = "error"
        error_msg = f"Tool '{action}' failed ({type(exc).__name__})."
        failures.append(error_msg)

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace.append(
        {
            "step": "lookup",
            "tool": action,
            "status": status,
            "evidence_id": evidence_id,
            "timing_ms": elapsed_ms,
            "error": error_msg,
        }
    )
    return {
        "collected_evidence": collected,
        "attempted_tools": attempted,
        "similar_cases_context": similar_ctx,
        "remaining_budget": remaining,
        "tool_failures": failures,
        "selected_action": None,
        "trace": trace,
    }


def assess_node(state: InvestigationState, *, deps: GraphRuntime) -> dict[str, Any]:
    started = time.perf_counter()
    packet = deps.packet(state)
    obtained_events = _reconstruct_events(
        packet,
        state.get("collected_evidence") or {},
        state.get("visible_identity"),
    )
    assessment = evaluate_policy_from_events(obtained_events, minute=state["minute"])
    assessment_dict = assessment.model_dump(mode="json")
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    trace = list(state.get("trace") or [])
    trace.append(
        {
            "step": "assess",
            "tool": "policy_engine",
            "status": assessment.recommendation.lower(),
            "evidence_id": ",".join(assessment.evidence_ids) or None,
            "timing_ms": elapsed_ms,
            "error": None,
        }
    )
    return {
        "policy_assessment": assessment_dict,
        "policy_verdict": assessment.recommendation,
        "policy_rule_id": assessment.rule_id,
        "reasons": [assessment.reason],
        "trace": trace,
    }
