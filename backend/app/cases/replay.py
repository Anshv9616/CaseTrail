"""Load synthetic fixtures and assemble UTC replay packets."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from app.config import CASES_FIXTURE_PATH, PRIOR_CASES_PATH
from app.schemas import ALL_SOURCES, CaseFixture, CaseSummary, Event, PriorCase, ReplayPacket


def load_cases(fixture_path: Path = CASES_FIXTURE_PATH) -> dict[str, CaseFixture]:
    """Load and validate all synthetic cases from disk.

    Each case is validated by Pydantic before any replay logic runs so bad
    timestamps, mismatched sources, or stray fields fail immediately.
    """
    raw_items = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        raise ValueError("Case fixture JSON must be a list of case objects.")

    cases: dict[str, CaseFixture] = {}
    for item in raw_items:
        case = CaseFixture.model_validate(item)
        if case.case_id in cases:
            raise ValueError(f"Duplicate case_id '{case.case_id}' in fixture file.")
        cases[case.case_id] = case
    return cases


def load_prior_cases(prior_path: Path = PRIOR_CASES_PATH) -> list[PriorCase]:
    """Load separately seeded previously closed synthetic cases."""
    raw_items = json.loads(prior_path.read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        raise ValueError("Prior cases fixture JSON must be a list of objects.")
    return [PriorCase.model_validate(item) for item in raw_items]


def list_cases(fixture_path: Path = CASES_FIXTURE_PATH) -> list[CaseSummary]:
    """Return neutral case metadata only (no verdicts, counts, or future hints)."""
    cases = load_cases(fixture_path)
    return [
        CaseSummary(
            case_id=case.case_id,
            title=case.title,
            start_time=case.start_time,
        )
        for case in cases.values()
    ]


def replay_case(
    case_id: str,
    minute: int,
    fixture_path: Path = CASES_FIXTURE_PATH,
) -> ReplayPacket:
    """Return only events observed on or before start_time + minute minutes.

    This is the core anti-leakage boundary: future events are dropped here so
    downstream code (tools, planner, API, UI) never receives them at all.
    """
    if isinstance(minute, bool) or not isinstance(minute, int) or minute < 0:
        raise ValueError(f"Replay minute must be a non-negative integer, got {minute!r}.")

    cases = load_cases(fixture_path)
    if case_id not in cases:
        raise KeyError(f"Unknown case_id '{case_id}'.")

    case = cases[case_id]
    cutoff = case.start_time + timedelta(minutes=minute)

    # Strict UTC comparison: only events at or before the cutoff survive.
    visible_events: list[Event] = sorted(
        (event for event in case.events if event.observed_at <= cutoff),
        key=lambda ev: (ev.observed_at, ev.event_id),
    )

    return build_packet(case, minute, visible_events)


def build_packet(case: CaseSummary | CaseFixture, minute: int, visible_events: list[Event]) -> ReplayPacket:
    cutoff = case.start_time + timedelta(minutes=minute)
    observed_sources = {event.source for event in visible_events}
    # Compare against the fixed global source list so missing_sources never
    # reveals whether a future event actually exists in this case.
    missing_sources = [src for src in ALL_SOURCES if src not in observed_sources]

    return ReplayPacket(
        case_id=case.case_id,
        title=case.title,
        start_time=case.start_time,
        minute=minute,
        cutoff=cutoff,
        visible_events=visible_events,
        missing_sources=missing_sources,
    )
