"""Read-only LangChain tools scoped to a single cutoff-filtered ReplayPacket."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool

from app.cases.replay import load_prior_cases
from app.config import PRIOR_CASES_PATH
from app.schemas import Event, EventSource, ReplayPacket

UNKNOWN_MARKER = "UNKNOWN"
MAX_SIMILAR_CASES = 2


def make_missing_result(source: EventSource) -> dict[str, Any]:
    """Return the exact same unknown marker for missing and future records.

    This guarantees a tool caller cannot distinguish 'not yet happened' from
    'never existed' at the current cutoff.
    """
    return {
        "status": UNKNOWN_MARKER,
        "source": source,
        "event_id": None,
        "observed_at": None,
        "data": None,
        "message": f"No {source} record available at or before the current cutoff.",
    }


def _find_latest(packet: ReplayPacket, source: EventSource) -> Event | None:
    matches = [event for event in packet.visible_events if event.source == source]
    if not matches:
        return None
    return max(matches, key=lambda ev: (ev.observed_at, ev.event_id))


def _serialize_found(event: Event) -> dict[str, Any]:
    return {
        "status": "FOUND",
        "source": event.source,
        "event_id": event.event_id,
        "observed_at": event.observed_at.isoformat().replace("+00:00", "Z"),
        "data": event.details.model_dump(exclude={"source"}, exclude_none=True),
        "message": "Record retrieved from the cutoff-filtered case snapshot.",
    }


def build_case_tools(
    packet: ReplayPacket,
    prior_path: Path = PRIOR_CASES_PATH,
    policy_search_fn: Callable[[str], list[dict[str, Any]]] | None = None,
) -> list[BaseTool]:
    """Create five narrow, read-only LangChain tools bound to one ReplayPacket.

    The server captures `packet` (already filtered to observed_at <= cutoff)
    inside closures so callers cannot pass arbitrary case IDs, timestamps,
    file paths, or SQL statements.
    """
    bound_case_id = packet.case_id
    bound_start_time = packet.start_time

    @tool
    def device_lookup() -> dict[str, Any]:
        """Look up endpoint device management status for the current case and cutoff."""
        event = _find_latest(packet, "endpoint")
        if event is None:
            return make_missing_result("endpoint")
        return _serialize_found(event)

    @tool
    def file_activity() -> dict[str, Any]:
        """Look up storage file download count for the current case and cutoff."""
        event = _find_latest(packet, "storage")
        if event is None:
            return make_missing_result("storage")
        return _serialize_found(event)

    @tool
    def approval_lookup() -> dict[str, Any]:
        """Look up matching helpdesk transfer approval for the current case and cutoff."""
        matches = [
            event
            for event in packet.visible_events
            if event.source == "helpdesk" and event.details.matching_transfer is True
        ]
        if not matches:
            return make_missing_result("helpdesk")
        latest = max(matches, key=lambda ev: (ev.observed_at, ev.event_id))
        return _serialize_found(latest)

    @tool
    def similar_cases() -> dict[str, Any]:
        """Return up to two previously closed synthetic cases for historical analogy only."""
        priors = load_prior_cases(prior_path)
        eligible = [
            prior
            for prior in priors
            if prior.case_id != bound_case_id and prior.closed_at < bound_start_time
        ]
        eligible.sort(key=lambda item: (item.closed_at, item.case_id), reverse=True)
        selected = eligible[:MAX_SIMILAR_CASES]
        return {
            "status": "FOUND" if selected else UNKNOWN_MARKER,
            "kind": "historical_analogy",
            "cases": [
                {
                    "case_id": item.case_id,
                    "closed_at": item.closed_at.isoformat().replace("+00:00", "Z"),
                    "title": item.title,
                    "summary": item.summary,
                    "signals": item.signals.model_dump(mode="json"),
                    "resolution_note": item.resolution_note,
                }
                for item in selected
            ],
            "warning": (
                "Historical analogy only. Never treat prior cases as current evidence "
                "or as a verdict for the active investigation."
            ),
        }

    @tool
    def search_policy(query: str) -> dict[str, Any]:
        """Search the local CaseTrail policy corpus active at the current cutoff."""
        cleaned = query.strip()
        if not cleaned:
            return {
                "status": "EMPTY_QUERY",
                "query": "",
                "passages": [],
                "message": "Provide a non-empty policy search query.",
            }
        if policy_search_fn is None:
            return {
                "status": "NOT_CONFIGURED",
                "query": cleaned,
                "passages": [],
                "message": "Local policy search index will be connected on Day 4.",
            }
        passages = policy_search_fn(cleaned)
        return {
            "status": "FOUND" if passages else "NO_MATCHES",
            "query": cleaned,
            "passages": passages,
            "message": f"Returned {len(passages)} active policy passage(s).",
        }

    return [
        device_lookup,
        file_activity,
        approval_lookup,
        similar_cases,
        search_policy,
    ]
