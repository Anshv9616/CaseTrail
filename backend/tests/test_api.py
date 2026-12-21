"""Day 7 tests: FastAPI routes, HTTP error codes, and review isolation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api import create_app
from app.graph import CaseTrailService


def _make_client(tmp_path: Path) -> tuple[TestClient, CaseTrailService]:
    svc = CaseTrailService(
        checkpoints_db_path=tmp_path / "checkpoints.db",
        store_db_path=tmp_path / "casetrail.db",
    )
    app = create_app(service=svc)
    return TestClient(app), svc


def test_api_health_cases_and_replay_contracts(tmp_path: Path) -> None:
    client, svc = _make_client(tmp_path)
    try:
        with client:
            health = client.get("/health")
            assert health.status_code == 200
            body = health.json()
            assert body["status"] == "ok"
            assert body["default_planner_mode"] == "local"
            assert "GROQ_API_KEY" not in health.text

            cases = client.get("/cases")
            assert cases.status_code == 200
            case_list = cases.json()
            assert len(case_list) == 6
            for item in case_list:
                assert set(item.keys()) == {"case_id", "title"}

            replay_m2 = client.get("/cases/DEMO-B/replay", params={"minute": 2})
            assert replay_m2.status_code == 200
            assert "DEMO-B-E03" not in replay_m2.text
            assert "DEMO-B-E04" not in replay_m2.text
            assert replay_m2.json()["policy"]["recommendation"] == "WAIT"
            assert replay_m2.json()["policy_source"]["policy_id"] == "P4"
            late = client.get("/cases/DEMO-B/replay", params={"minute": 12})
            assert late.json()["policy_source"]["version"] == "1.0"
            assert late.json()["policy_source"]["policy_id"] == "P3"
            assert "FUTURE_VERSION_V2" not in late.text

            missing_case = client.get("/cases/NO-SUCH-CASE/replay", params={"minute": 2})
            assert missing_case.status_code == 404

            bad_min = client.get("/cases/DEMO-B/replay", params={"minute": -5})
            assert bad_min.status_code == 422
    finally:
        svc.close()


def test_api_investigation_lifecycle_override_and_conflict(tmp_path: Path) -> None:
    client, svc = _make_client(tmp_path)
    try:
        with client:
            # Start DEMO-B at minute 12 -> pauses awaiting review.
            started = client.post(
                "/investigations", json={"case_id": "DEMO-B", "minute": 12}
            )
            assert started.status_code == 201
            run = started.json()
            run_id = run["run_id"]
            assert run["status"] == "awaiting_review"
            assert run["proposed_recommendation"] == "ESCALATE"

            # Reload pending run.
            fetched = client.get(f"/investigations/{run_id}")
            assert fetched.status_code == 200
            assert fetched.json()["run_id"] == run_id

            # Unknown run ID -> 404.
            assert client.get("/investigations/RUN-UNKNOWN").status_code == 404

            # Override without note -> 422.
            bad_override = client.post(
                f"/investigations/{run_id}/review",
                json={"decision": "ROUTINE", "note": ""},
            )
            assert bad_override.status_code == 422

            # Accept decision -> completes graph.
            reviewed = client.post(
                f"/investigations/{run_id}/review",
                json={"decision": "ESCALATE", "note": "Transfer not approved"},
            )
            assert reviewed.status_code == 200
            assert reviewed.json()["status"] == "completed"
            assert reviewed.json()["human_decision"]["decision"] == "ESCALATE"

            # Duplicate review -> 409 Conflict.
            dup = client.post(
                f"/investigations/{run_id}/review",
                json={"decision": "ROUTINE", "note": "Second attempt"},
            )
            assert dup.status_code == 409

            # History lists the archived run cleanly without mutating active replay.
            hist = client.get("/investigations")
            assert hist.status_code == 200
            assert len(hist.json()) == 1
            assert hist.json()[0]["run_id"] == run_id
            assert hist.json()[0]["human_decision"]["decision"] == "ESCALATE"

            # Replay at minute 2 remains unaffected by completed minute 12 run.
            m2 = client.get("/cases/DEMO-B/replay", params={"minute": 2})
            assert m2.status_code == 200
            assert m2.json()["policy"]["recommendation"] == "WAIT"
            assert "DEMO-B-E03" not in m2.text
    finally:
        svc.close()
