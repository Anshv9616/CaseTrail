"""Apply the ordered P1-P5 rules to the evidence supplied."""

from __future__ import annotations

from app.schemas import ApprovalStatus, Event, EventSource, PolicyAssessment, ReplayPacket

FAILURE_THRESHOLD = 5
LARGE_DOWNLOAD_THRESHOLD = 100
OBSERVATION_WINDOW_MINUTES = 12


def _latest_event_by_source(events: list[Event], source: EventSource) -> Event | None:
    matches = [ev for ev in events if ev.source == source]
    if not matches:
        return None
    return max(matches, key=lambda ev: (ev.observed_at, ev.event_id))


def _latest_matching_helpdesk(events: list[Event]) -> Event | None:
    matches = [
        ev
        for ev in events
        if ev.source == "helpdesk" and ev.details.matching_transfer is True
    ]
    if not matches:
        return None
    return max(matches, key=lambda ev: (ev.observed_at, ev.event_id))


def evaluate_policy_from_events(events: list[Event], minute: int) -> PolicyAssessment:
    """Evaluate fictional CaseTrail rules P1-P5 using ONLY the provided events.

    Keeping this function decoupled from ReplayPacket lets Day 3's LangGraph
    `assess` node pass only the evidence collected by tools.
    """
    if isinstance(minute, bool) or not isinstance(minute, int) or minute < 0:
        raise ValueError(f"Replay minute must be a non-negative integer, got {minute!r}.")

    identity = _latest_event_by_source(events, "identity")
    endpoint = _latest_event_by_source(events, "endpoint")
    helpdesk = _latest_matching_helpdesk(events)
    storage = _latest_event_by_source(events, "storage")

    failed_attempts = identity.details.failed_attempts if identity else None
    new_location = identity.details.new_location if identity else None
    managed_device = endpoint.details.managed_device if endpoint else None
    downloaded_files = storage.details.downloaded_files if storage else None

    # Critical invariant: a missing approval event is UNKNOWN, never False.
    approval_status: ApprovalStatus = "UNKNOWN"
    if helpdesk is not None:
        approval_status = "APPROVED" if helpdesk.details.approved else "DENIED"

    missing_evidence: list[EventSource] = []
    if identity is None:
        missing_evidence.append("identity")
    if new_location is True and endpoint is None:
        missing_evidence.append("endpoint")
    if storage is None:
        missing_evidence.append("storage")
    if (
        downloaded_files is not None
        and downloaded_files >= LARGE_DOWNLOAD_THRESHOLD
        and approval_status == "UNKNOWN"
    ):
        missing_evidence.append("helpdesk")

    # P1: At least 5 failed sign-in attempts -> ESCALATE (approval cannot cancel).
    if failed_attempts is not None and failed_attempts >= FAILURE_THRESHOLD:
        assert identity is not None
        return PolicyAssessment(
            recommendation="ESCALATE",
            rule_id="P1",
            reason=(
                f"Observed {failed_attempts} failed sign-in attempts "
                f"(threshold >= {FAILURE_THRESHOLD}). Approval does not cancel P1."
            ),
            evidence_ids=[identity.event_id],
            missing_evidence=missing_evidence,
            approval_status=approval_status,
        )

    # P2: New location + confirmed unmanaged device -> ESCALATE (approval cannot cancel).
    if new_location is True and managed_device is False:
        assert identity is not None and endpoint is not None
        return PolicyAssessment(
            recommendation="ESCALATE",
            rule_id="P2",
            reason=(
                "Sign-in from a new location on a confirmed unmanaged device. "
                "Approval does not cancel P2."
            ),
            evidence_ids=[identity.event_id, endpoint.event_id],
            missing_evidence=missing_evidence,
            approval_status=approval_status,
        )

    # P3: >= 100 downloads + explicit denial (approved=False) -> ESCALATE.
    if (
        downloaded_files is not None
        and downloaded_files >= LARGE_DOWNLOAD_THRESHOLD
        and approval_status == "DENIED"
    ):
        assert helpdesk is not None and storage is not None
        return PolicyAssessment(
            recommendation="ESCALATE",
            rule_id="P3",
            reason=(
                f"Downloaded {downloaded_files} files (threshold >= {LARGE_DOWNLOAD_THRESHOLD}) "
                "with a matching helpdesk record explicitly marked approved=false."
            ),
            evidence_ids=[helpdesk.event_id, storage.event_id],
            missing_evidence=missing_evidence,
            approval_status=approval_status,
        )

    # P4: Under 12 minutes OR missing required evidence at/after minute 12 -> WAIT.
    if minute < OBSERVATION_WINDOW_MINUTES:
        observed_ids = [ev.event_id for ev in (identity, endpoint, helpdesk, storage) if ev]
        return PolicyAssessment(
            recommendation="WAIT",
            rule_id="P4",
            reason=(
                f"No escalation rule matched, and replay window (+{minute}m) is under "
                f"{OBSERVATION_WINDOW_MINUTES} minutes."
            ),
            evidence_ids=observed_ids,
            missing_evidence=missing_evidence,
            approval_status=approval_status,
        )

    if missing_evidence:
        observed_ids = [ev.event_id for ev in (identity, endpoint, helpdesk, storage) if ev]
        return PolicyAssessment(
            recommendation="WAIT",
            rule_id="P4",
            reason=(
                "Required evidence is still missing at or after minute "
                f"{OBSERVATION_WINDOW_MINUTES}: {', '.join(missing_evidence)}."
            ),
            evidence_ids=observed_ids,
            missing_evidence=missing_evidence,
            approval_status=approval_status,
        )

    # P5: Otherwise -> ROUTINE.
    evidence_ids = [ev.event_id for ev in (identity, endpoint, helpdesk, storage) if ev]
    reason_detail = (
        f"Large transfer ({downloaded_files} files) has matching approval=true "
        "and no P1/P2 escalation rule matched."
        if downloaded_files is not None and downloaded_files >= LARGE_DOWNLOAD_THRESHOLD
        else f"No escalation rule matched and download count ({downloaded_files}) is below {LARGE_DOWNLOAD_THRESHOLD}."
    )
    return PolicyAssessment(
        recommendation="ROUTINE",
        rule_id="P5",
        reason=reason_detail,
        evidence_ids=evidence_ids,
        missing_evidence=[],
        approval_status=approval_status,
    )


def evaluate_policy(packet: ReplayPacket) -> PolicyAssessment:
    """Evaluate P1-P5 across all events visible inside a ReplayPacket."""
    return evaluate_policy_from_events(packet.visible_events, minute=packet.minute)
