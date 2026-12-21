"""Regression cases reproduced during the CaseTrail review."""

import json
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from app.api import create_app
from app.config import PROJECT_ROOT
from app.graph import CaseTrailService
from app.storage.investigations import DuplicateReviewError


def service(tmp_path, model=None):
    return CaseTrailService(store_db_path=tmp_path / "store.db",
                            checkpoints_db_path=tmp_path / "graph.db", llm_override=model)


class Model:
    def __init__(self, steps, summary):
        self.steps = iter(steps)
        self.summary = summary
        self.offered = []

    def bind_tools(self, tools):
        self.offered.append([t.name for t in tools])
        return SimpleNamespace(invoke=self.plan)

    def plan(self, messages):
        tool = next(self.steps, None)
        return SimpleNamespace(tool_calls=[{"name": tool, "args": {}}] if tool else [])

    def invoke(self, messages):
        allowed = json.loads(messages[1].content)["allowed_report"]
        summary = {
            "short_summary": allowed["summaries"][1],
            "unresolved_questions": allowed["unresolved_questions"],
            "proposed_next_step": allowed["proposed_next_step"],
            "evidence_refs": ["DEMO-B-E03", "DEMO-B-E04"],
            "policy_refs": ["P3"],
            **self.summary,
        }
        return SimpleNamespace(content=json.dumps(summary))


def test_approval_ineligible_before_download_and_safe_report_accepted(tmp_path):
    model = Model(["approval_lookup", "file_activity", "approval_lookup"], {})
    svc = service(tmp_path, model)
    try:
        run = svc.start_investigation("DEMO-B", 12, planner_mode="groq")
        assert "approval_lookup" not in model.offered[0]
        assert "approval_lookup" in model.offered[2]
        assert [t["tool"] for t in run["trace"] if t["step"] == "lookup"] == [
            "device_lookup", "file_activity", "approval_lookup"]
        assert run["fallback_used"]
        assert run["report"]["mode"] == "groq"
    finally:
        svc.close()


@pytest.mark.parametrize("field", ["short_summary", "proposed_next_step", "unresolved_questions"])
def test_contradictory_model_prose_rejected_even_with_correct_ids(tmp_path, field):
    text = "Transfer approved. ROUTINE."
    model = Model(["device_lookup", "file_activity", "approval_lookup"],
                  {field: [text] if field == "unresolved_questions" else text})
    svc = service(tmp_path, model)
    try:
        run = svc.start_investigation("DEMO-B", 12, planner_mode="groq")
        assert run["report"]["mode"] == "local"
        assert run["report"]["validation_fallback"] is True
        assert text not in json.dumps(run)
        assert run["proposed_recommendation"] == "ESCALATE"
    finally:
        svc.close()


def test_future_references_hidden_even_in_trace_and_archive(tmp_path):
    model = Model(["DEMO-B-E04", "file_activity"], {})
    svc = service(tmp_path, model)
    try:
        run = svc.start_investigation("DEMO-B", 2, planner_mode="groq")
        assert run["validation_warnings"]
        for packet in (run, svc.get_investigation(run["run_id"]), svc.list_investigations()):
            assert "DEMO-B-E03" not in json.dumps(packet)
            assert "DEMO-B-E04" not in json.dumps(packet)
    finally:
        svc.close()


def test_failed_review_retries_exact_checkpoint_only_after_restart(tmp_path, monkeypatch):
    svc = service(tmp_path)
    run_id = svc.start_investigation("DEMO-B", 12)["run_id"]

    def fail(**kwargs):
        raise OSError("simulated write failure")

    monkeypatch.setattr(svc.store, "record_review_once", fail)
    try:
        with pytest.raises(OSError):
            svc.resume_review(run_id, "WAIT", "first")
    finally:
        svc.close()
    svc = service(tmp_path)
    try:
        with pytest.raises(DuplicateReviewError, match="pending recovery"):
            svc.resume_review(run_id, "ESCALATE", "second")
        completed = svc.resume_review(run_id, "WAIT", "first")
        assert completed["human_decision"]["decision"] == "WAIT"
        assert completed["status"] == "completed"
        with pytest.raises(DuplicateReviewError):
            svc.resume_review(run_id, "WAIT", "first")
    finally:
        svc.close()


def test_api_sqlite_cutoffs_strict_inputs_and_archive(tmp_path, monkeypatch):
    svc = service(tmp_path)
    try:
        with TestClient(create_app(svc)) as client:
            monkeypatch.setenv("RETRIEVAL_BACKEND", "pgvector")
            assert client.get("/health").json()["default_retrieval_backend"] == "pgvector"
            assert client.post("/investigations", json={"case_id": "DEMO-B", "minute": True}).status_code == 422
            for cid in ("DEMO-A", "DEMO-B"):
                for m in (0, 2, 6, 11, 12):
                    run = client.post("/investigations", json={"case_id": cid, "minute": m}).json()
                    assert run["fallback_used"] and run["retrieval_backend"] == "keyword"
                    assert run["proposed_recommendation"] == (
                        "WAIT" if m < 12 else ("ROUTINE" if cid == "DEMO-A" else "ESCALATE"))
                    assert client.get("/investigations/" + run["run_id"]).json() == run
                    for i, observed in enumerate((0, 2, 6, 12), 1):
                        if observed > m:
                            assert f"{cid}-E0{i}" not in json.dumps(run)
                            assert f"09:{observed:02d}:00" not in json.dumps(run)
            assert "report" not in client.get("/investigations").json()[0]
            assert svc.store.conn.execute("SELECT count(*) FROM synthetic_events").fetchone()[0] > 0
            svc.store.conn.execute("DELETE FROM synthetic_events WHERE case_id = 'DEMO-B'")
            assert not svc.events.replay("DEMO-B", 12).visible_events
            assert svc.get_investigation(run["run_id"]) == run
    finally:
        svc.close()


def test_history_restores_case_minute_and_submission_target(tmp_path, monkeypatch):
    svc = service(tmp_path)
    try:
        with TestClient(create_app(svc)) as client:
            monkeypatch.setattr(httpx, "Client", lambda **kwargs: nullcontext(client))
            app = AppTest.from_file(str(PROJECT_ROOT / "ui.py"), default_timeout=20).run()

            def click(label):
                next(b for b in app.button if b.label == label).click().run()
                assert not app.exception

            click("12m")
            click("Run investigation")
            first = svc.list_investigations()[0]["run_id"]
            app.selectbox(key="selected_case").select("DEMO-B").run()
            click("2m")
            assert not any(b.label == "Submit human decision" for b in app.button)
            click("Run investigation")
            app.button(key="open_" + first).click().run()
            assert not app.exception
            assert app.selectbox(key="selected_case").value == "DEMO-A"
            assert app.slider[0].value == 12
            assert "DEMO-A-E04" in str([x.label for x in app.expander])
            click("Submit human decision")
            assert svc.get_investigation(first)["status"] == "completed"
            assert svc.list_investigations()[0]["status"] == "awaiting_review"
            assert len(svc.list_investigations()) == 2
    finally:
        svc.close()
