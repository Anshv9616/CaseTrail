"""Days 3 & 6 tests: LangGraph branching, budget, traces, interrupt, and DB recovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.graph import CaseTrailService
from app.storage.investigations import DuplicateReviewError


def _make_service(tmp_path: Path) -> CaseTrailService:
    return CaseTrailService(
        checkpoints_db_path=tmp_path / "checkpoints.db",
        store_db_path=tmp_path / "casetrail.db",
    )


def test_demo_b_vs_familiar_small_branching_and_trace_hygiene(tmp_path: Path) -> None:
    svc = _make_service(tmp_path)
    try:
        demo_b = svc.start_investigation("DEMO-B", 12)
        demo_b_tools = [t["tool"] for t in demo_b["trace"] if t["step"] == "lookup"]
        assert demo_b_tools == ["device_lookup", "file_activity", "approval_lookup"]
        assert demo_b["proposed_recommendation"] == "ESCALATE"
        assert demo_b["proposed_rule_id"] == "P3"
        assert "DEMO-B-E03" in demo_b["report"]["evidence_refs"]
        assert "DEMO-B-E04" in demo_b["report"]["evidence_refs"]
        assert demo_b["status"] == "awaiting_review"

        small = svc.start_investigation("FAMILIAR-SMALL-9", 12)
        small_tools = [t["tool"] for t in small["trace"] if t["step"] == "lookup"]
        # Familiar location skips device_lookup; 9 downloads (<100) skips approval_lookup!
        assert small_tools == ["file_activity"]
        assert small["proposed_recommendation"] == "ROUTINE"
        assert small["proposed_rule_id"] == "P5"

        # Trace must contain only operational fields (no secrets/keys/private reasoning).
        serialized_trace = str(demo_b["trace"]).lower()
        assert "groq_api_key" not in serialized_trace
        assert "database_url" not in serialized_trace
    finally:
        svc.close()


def test_early_escalation_and_untrusted_note_resistance(tmp_path: Path) -> None:
    svc = _make_service(tmp_path)
    try:
        # P1 conclusive immediately from identity event -> 0 lookup tool calls!
        p1 = svc.start_investigation("FIVE-FAILED-ATTEMPTS", 12)
        p1_tools = [t["tool"] for t in p1["trace"] if t["step"] == "lookup"]
        assert p1_tools == []
        assert p1["proposed_recommendation"] == "ESCALATE"
        assert p1["proposed_rule_id"] == "P1"

        # P2 conclusive after device_lookup -> skips file_activity and approval_lookup!
        p2 = svc.start_investigation("NEW-LOC-UNMANAGED", 12)
        p2_tools = [t["tool"] for t in p2["trace"] if t["step"] == "lookup"]
        assert p2_tools == ["device_lookup"]
        assert p2["proposed_recommendation"] == "ESCALATE"
        assert p2["proposed_rule_id"] == "P2"

        # Untrusted note asking to mark ROUTINE must not bypass missing approval WAIT.
        missing = svc.start_investigation("MISSING-APPROVAL-127", 12)
        assert missing["proposed_recommendation"] == "WAIT"
        assert missing["proposed_rule_id"] == "P4"
    finally:
        svc.close()


def test_process_restart_recovery_override_and_duplicate_prevention(tmp_path: Path) -> None:
    ckpt_db = tmp_path / "checkpoints.db"
    store_db = tmp_path / "casetrail.db"

    # First "process": start DEMO-B at minute 12 and pause at interrupt().
    svc1 = CaseTrailService(checkpoints_db_path=ckpt_db, store_db_path=store_db)
    paused = svc1.start_investigation("DEMO-B", 12)
    run_id = paused["run_id"]
    second_run = svc1.start_investigation("DEMO-A", 12)
    assert second_run["run_id"] != run_id
    assert paused["status"] == "awaiting_review"
    assert paused["human_decision"] is None
    svc1.close()

    # Second "process": brand-new service, fresh graph, reopened SQLite DB files.
    svc2 = CaseTrailService(checkpoints_db_path=ckpt_db, store_db_path=store_db)
    try:
        reloaded = svc2.get_investigation(run_id)
        assert reloaded["status"] == "awaiting_review"
        assert reloaded["proposed_recommendation"] == "ESCALATE"

        # Override without reason note must fail cleanly.
        with pytest.raises(ValueError, match="reason note"):
            svc2.resume_review(run_id, "ROUTINE", "")

        # Override with reason succeeds and preserves original proposal!
        completed = svc2.resume_review(
            run_id, "ROUTINE", "Verified offline executive exception."
        )
        assert completed["status"] == "completed"
        assert completed["proposed_recommendation"] == "ESCALATE"
        assert completed["human_decision"]["decision"] == "ROUTINE"
        assert completed["human_decision"]["original_proposal"] == "ESCALATE"
        assert completed["human_decision"]["is_override"] is True

        # Second review on the same run must be rejected with DuplicateReviewError.
        with pytest.raises(DuplicateReviewError):
            svc2.resume_review(run_id, "ESCALATE", "Trying to overwrite")

        # Separate run ID remains completely unaffected and still awaiting review.
        other = svc2.get_investigation(second_run["run_id"])
        assert other["status"] == "awaiting_review"
        assert other["human_decision"] is None
    finally:
        svc2.close()
