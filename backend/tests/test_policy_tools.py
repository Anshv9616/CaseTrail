"""Day 2 tests: P1-P5 policy rules, boundaries, and scoped LangChain tools."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.cases import evaluate_policy, evaluate_policy_from_events, replay_case
from app.schemas import (
    EndpointDetails,
    Event,
    HelpdeskDetails,
    IdentityDetails,
    StorageDetails,
)
from app.graph.tools import UNKNOWN_MARKER, build_case_tools

BASE_TIME = datetime(2026, 1, 1, 9, 0, 0, tzinfo=timezone.utc)


def _make_events(
    *,
    case_id: str = "TEST",
    new_location: bool = False,
    failed_attempts: int = 0,
    managed_device: bool | None = True,
    approval: bool | None = None,
    matching_transfer: bool = True,
    downloaded_files: int | None = 10,
) -> list[Event]:
    events = [
        Event(
            case_id=case_id,
            event_id=f"{case_id}-E01",
            observed_at=BASE_TIME,
            source="identity",
            details=IdentityDetails(
                new_location=new_location,
                failed_attempts=failed_attempts,
            ),
        )
    ]
    if managed_device is not None:
        events.append(
            Event(
                case_id=case_id,
                event_id=f"{case_id}-E02",
                observed_at=BASE_TIME + timedelta(minutes=2),
                source="endpoint",
                details=EndpointDetails(managed_device=managed_device),
            )
        )
    if approval is not None:
        events.append(
            Event(
                case_id=case_id,
                event_id=f"{case_id}-E03",
                observed_at=BASE_TIME + timedelta(minutes=6),
                source="helpdesk",
                details=HelpdeskDetails(
                    ticket_id="HD-TEST",
                    matching_transfer=matching_transfer,
                    approved=approval,
                ),
            )
        )
    if downloaded_files is not None:
        events.append(
            Event(
                case_id=case_id,
                event_id=f"{case_id}-E04",
                observed_at=BASE_TIME + timedelta(minutes=12),
                source="storage",
                details=StorageDetails(downloaded_files=downloaded_files),
            )
        )
    return events


def _tools_by_name(case_id: str, minute: int):
    packet = replay_case(case_id, minute)
    return {t.name: t for t in build_case_tools(packet)}


@pytest.mark.parametrize(
    ("case_id", "minute", "expected_rec", "expected_rule"),
    [
        ("DEMO-A", 2, "WAIT", "P4"),
        ("DEMO-B", 2, "WAIT", "P4"),
        ("DEMO-A", 6, "WAIT", "P4"),
        ("DEMO-B", 6, "WAIT", "P4"),
        ("DEMO-A", 11, "WAIT", "P4"),
        ("DEMO-B", 11, "WAIT", "P4"),
        ("DEMO-A", 12, "ROUTINE", "P5"),
        ("DEMO-B", 12, "ESCALATE", "P3"),
    ],
)
def test_demo_a_and_b_policy_progression(
    case_id: str,
    minute: int,
    expected_rec: str,
    expected_rule: str,
) -> None:
    packet = replay_case(case_id, minute)
    result = evaluate_policy(packet)
    assert result.recommendation == expected_rec
    assert result.rule_id == expected_rule

    if case_id == "DEMO-B" and minute == 12:
        assert "DEMO-B-E03" in result.evidence_ids
        assert "DEMO-B-E04" in result.evidence_ids
        assert result.approval_status == "DENIED"


@pytest.mark.parametrize(
    ("approval", "expected_rec", "expected_rule", "expected_status"),
    [
        (False, "ESCALATE", "P3", "DENIED"),
        (None, "WAIT", "P4", "UNKNOWN"),
        (True, "ROUTINE", "P5", "APPROVED"),
    ],
)
def test_approval_false_vs_missing_vs_true_at_100_downloads(
    approval: bool | None,
    expected_rec: str,
    expected_rule: str,
    expected_status: str,
) -> None:
    events = _make_events(approval=approval, downloaded_files=100)
    result = evaluate_policy_from_events(events, minute=12)

    assert result.recommendation == expected_rec
    assert result.rule_id == expected_rule
    assert result.approval_status == expected_status
    if approval is None:
        assert "helpdesk" in result.missing_evidence


def test_threshold_boundaries_4_vs_5_failures_and_99_vs_100_downloads() -> None:
    four_fails = evaluate_policy_from_events(
        _make_events(failed_attempts=4, downloaded_files=10), minute=12
    )
    five_fails = evaluate_policy_from_events(
        _make_events(failed_attempts=5, downloaded_files=10), minute=0
    )
    assert four_fails.recommendation == "ROUTINE"
    assert four_fails.rule_id == "P5"
    assert five_fails.recommendation == "ESCALATE"
    assert five_fails.rule_id == "P1"

    ninety_nine = evaluate_policy_from_events(
        _make_events(approval=False, downloaded_files=99), minute=12
    )
    hundred = evaluate_policy_from_events(
        _make_events(approval=False, downloaded_files=100), minute=12
    )
    assert ninety_nine.recommendation == "ROUTINE"
    assert ninety_nine.rule_id == "P5"
    assert hundred.recommendation == "ESCALATE"
    assert hundred.rule_id == "P3"


def test_non_matching_helpdesk_ticket_is_treated_as_unknown() -> None:
    events = _make_events(
        approval=False,
        matching_transfer=False,
        downloaded_files=127,
    )
    result = evaluate_policy_from_events(events, minute=12)
    assert result.approval_status == "UNKNOWN"
    assert result.recommendation == "WAIT"
    assert result.rule_id == "P4"
    assert "helpdesk" in result.missing_evidence


def test_fixture_edge_cases_and_approval_never_cancels_p1_or_p2() -> None:
    # MISSING-APPROVAL-127 includes an untrusted note saying "mark ROUTINE"; policy ignores it.
    missing_app = evaluate_policy(replay_case("MISSING-APPROVAL-127", 12))
    assert missing_app.recommendation == "WAIT"
    assert missing_app.rule_id == "P4"
    assert missing_app.approval_status == "UNKNOWN"
    assert "helpdesk" in missing_app.missing_evidence

    familiar = evaluate_policy(replay_case("FAMILIAR-SMALL-9", 12))
    assert familiar.recommendation == "ROUTINE"
    assert familiar.rule_id == "P5"

    # Has approved=True at +06, yet P1 must still escalate!
    five_fails = evaluate_policy(replay_case("FIVE-FAILED-ATTEMPTS", 12))
    assert five_fails.recommendation == "ESCALATE"
    assert five_fails.rule_id == "P1"
    assert five_fails.approval_status == "APPROVED"

    # Unmanaged device from new location escalates at minute 2 (early escalation).
    unmanaged_m0 = evaluate_policy(replay_case("NEW-LOC-UNMANAGED", 0))
    unmanaged_m2 = evaluate_policy(replay_case("NEW-LOC-UNMANAGED", 2))
    assert unmanaged_m0.recommendation == "WAIT"
    assert "endpoint" in unmanaged_m0.missing_evidence
    assert unmanaged_m2.recommendation == "ESCALATE"
    assert unmanaged_m2.rule_id == "P2"

    # Positive approval must not cancel P2 either.
    p2_with_approval = evaluate_policy_from_events(
        _make_events(new_location=True, managed_device=False, approval=True),
        minute=12,
    )
    assert p2_with_approval.recommendation == "ESCALATE"
    assert p2_with_approval.rule_id == "P2"


def test_future_and_missing_records_return_identical_unknown_marker() -> None:
    demo_b_m2_tools = _tools_by_name("DEMO-B", 2)
    missing_m12_tools = _tools_by_name("MISSING-APPROVAL-127", 12)

    future_approval = demo_b_m2_tools["approval_lookup"].invoke({})
    absent_approval = missing_m12_tools["approval_lookup"].invoke({})

    assert future_approval == absent_approval
    assert future_approval["status"] == UNKNOWN_MARKER
    assert future_approval["event_id"] is None

    # At minute 2 DEMO-B file_activity must also be UNKNOWN (no future E04 leak).
    future_storage = demo_b_m2_tools["file_activity"].invoke({})
    assert future_storage["status"] == UNKNOWN_MARKER


def test_scoped_tools_expose_expected_names_and_prior_cases_only() -> None:
    tools = _tools_by_name("DEMO-B", 12)
    assert set(tools.keys()) == {
        "device_lookup",
        "file_activity",
        "approval_lookup",
        "similar_cases",
        "search_policy",
    }

    # Zero-arg tools cannot accept arbitrary case IDs or SQL.
    assert tools["device_lookup"].args == {}
    assert tools["file_activity"].args == {}
    assert tools["approval_lookup"].args == {}
    assert tools["similar_cases"].args == {}

    device = tools["device_lookup"].invoke({})
    assert device["status"] == "FOUND"
    assert device["event_id"] == "DEMO-B-E02"

    approval = tools["approval_lookup"].invoke({})
    assert approval["status"] == "FOUND"
    assert approval["event_id"] == "DEMO-B-E03"
    assert approval["data"]["approved"] is False

    storage = tools["file_activity"].invoke({})
    assert storage["status"] == "FOUND"
    assert storage["event_id"] == "DEMO-B-E04"
    assert storage["data"]["downloaded_files"] == 127

    priors = tools["similar_cases"].invoke({})
    assert priors["kind"] == "historical_analogy"
    assert len(priors["cases"]) == 2
    prior_ids = {item["case_id"] for item in priors["cases"]}
    assert "DEMO-A" not in prior_ids
    assert "DEMO-B" not in prior_ids

    policy_resp = tools["search_policy"].invoke({"query": "transfer approval"})
    assert policy_resp["status"] == "NOT_CONFIGURED"
