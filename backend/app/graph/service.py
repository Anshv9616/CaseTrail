"""Manage investigation lifetimes, checkpoints and review recovery."""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from threading import RLock
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.config import (
    CASES_FIXTURE_PATH,
    CHECKPOINTS_DB_PATH,
    POLICIES_PATH,
    PRIOR_CASES_PATH,
    STORE_DB_PATH,
    get_settings,
)
from app.graph.state import InvestigationState, RECURSION_LIMIT, VALID_DECISIONS
from app.graph.workflow import build_investigation_graph
from app.retrieval import PgVectorPolicyAdapter
from app.storage.events import EventRepository
from app.storage.investigations import DuplicateReviewError, InvestigationStore


class CaseTrailService:
    """Single-process orchestrator keeping SQLite checkpointer & store alive."""

    def __init__(
        self,
        *,
        checkpoints_db_path: Path = CHECKPOINTS_DB_PATH,
        store_db_path: Path = STORE_DB_PATH,
        llm_override: Any | None = None,
        pgvector_adapter: PgVectorPolicyAdapter | None = None,
        fixture_path: Path = CASES_FIXTURE_PATH,
        prior_path: Path = PRIOR_CASES_PATH,
        policy_path: Path = POLICIES_PATH,
    ) -> None:
        self.checkpoints_db_path = Path(checkpoints_db_path)
        self.checkpoints_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.fixture_path = fixture_path
        self._review_lock = RLock()
        self.store = InvestigationStore(store_db_path)
        self.events = EventRepository(self.store.conn, fixture_path)
        self._ckpt_conn = sqlite3.connect(
            str(self.checkpoints_db_path), check_same_thread=False
        )
        self.checkpointer = SqliteSaver(self._ckpt_conn)
        self.graph = build_investigation_graph(
            checkpointer=self.checkpointer,
            store=self.store,
            repository=self.events,
            llm_override=llm_override,
            pgvector_adapter=pgvector_adapter,
            fixture_path=fixture_path,
            prior_path=prior_path,
            policy_path=policy_path,
        )

    def close(self) -> None:
        self._ckpt_conn.close()
        self.store.close()

    def start_investigation(
        self,
        case_id: str,
        minute: int,
        *,
        planner_mode: str | None = None,
        retrieval_backend: str | None = None,
    ) -> dict[str, Any]:
        # Validate case & minute before allocating a run ID or checkpoint.
        packet = self.events.replay(case_id, minute)
        settings = get_settings()
        run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"
        config = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": RECURSION_LIMIT,
        }
        initial_state: InvestigationState = {
            "run_id": run_id,
            "case_id": case_id,
            "minute": minute,
            "planner_mode": planner_mode or settings.planner_mode,
            "retrieval_backend": retrieval_backend or settings.retrieval_backend,
        }
        result = self.graph.invoke(initial_state, config=config)
        record = self._state_to_record(result, status="awaiting_review")
        record["packet"] = {
            "visible_events": [ev.model_dump(mode="json") for ev in packet.visible_events],
            "missing_sources": list(packet.missing_sources),
            "similar_cases_context": result.get("similar_cases_context", []),
            "policy_assessment": result.get("policy_assessment"),
            "retrieval_meta": result.get("retrieval_meta"),
        }
        with self._review_lock:
            self.store.upsert_investigation(record)
        return self.get_investigation(run_id)

    def resume_review(
        self,
        run_id: str,
        decision: str,
        note: str,
    ) -> dict[str, Any]:
        with self._review_lock:
            return self._resume_review(run_id, decision, note)

    def _resume_review(self, run_id: str, decision: str, note: str) -> dict[str, Any]:
        existing = self.store.get_investigation(run_id)
        if existing is None:
            raise KeyError(f"Unknown investigation '{run_id}'.")
        if self.store.get_review(run_id) is not None or existing["status"] == "completed":
            raise DuplicateReviewError(
                f"Investigation '{run_id}' already has an accepted review."
            )

        clean_decision = decision.strip().upper()
        clean_note = note.strip()
        if clean_decision not in VALID_DECISIONS:
            raise ValueError(
                f"Decision must be one of {sorted(VALID_DECISIONS)}, got '{decision}'."
            )
        proposal = existing.get("proposed_recommendation") or "WAIT"
        if clean_decision != proposal and not clean_note:
            raise ValueError(
                "A short reason note is required when overriding the policy recommendation."
            )

        config = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": RECURSION_LIMIT,
        }
        checkpoint = self.graph.get_state(config)
        pending = checkpoint.values.get("human_decision")
        if pending:
            # A previous resume checkpointed a decision before the SQLite write failed.
            # A second Command(resume=...) would silently ignore the new payload.
            if (pending["decision"], pending["note"]) != (clean_decision, clean_note):
                raise DuplicateReviewError(
                    "An earlier review is pending recovery. Retry the original decision and note."
                )
            if "finalise" not in checkpoint.next:
                raise DuplicateReviewError("This investigation is already finalised.")
            result = self.graph.invoke(None, config=config)
        else:
            if "review" not in checkpoint.next:
                raise DuplicateReviewError("No matching review checkpoint is available.")
            result = self.graph.invoke(
                Command(resume={"decision": clean_decision, "note": clean_note}),
                config=config,
            )
        record = self._state_to_record(result, status="completed")
        record["created_at"] = existing["created_at"]
        self.store.upsert_investigation(record)
        return self.get_investigation(run_id)

    def get_investigation(self, run_id: str) -> dict[str, Any]:
        stored = self.store.get_investigation(run_id)
        if stored is None:
            raise KeyError(f"Unknown investigation '{run_id}'.")
        if "visible_events" in stored:
            return stored
        # Compatibility with archives created before immutable packet storage.
        packet = self.events.replay(stored["case_id"], stored["minute"])
        stored["visible_events"] = [
            ev.model_dump(mode="json") for ev in packet.visible_events
        ]
        stored["missing_sources"] = list(packet.missing_sources)
        return stored

    def list_investigations(self) -> list[dict[str, Any]]:
        return self.store.list_investigations()

    def _state_to_record(
        self, state: dict[str, Any], *, status: str
    ) -> dict[str, Any]:
        return {
            "run_id": state["run_id"],
            "case_id": state["case_id"],
            "minute": state["minute"],
            "cutoff": state["cutoff"],
            "status": status,
            "planner_mode": state.get("planner_used", state.get("planner_mode", "local")),
            "retrieval_backend": state.get(
                "retrieval_used", state.get("retrieval_backend", "keyword")
            ),
            "proposed_recommendation": state.get("policy_verdict"),
            "proposed_rule_id": state.get("policy_rule_id"),
            "fallback_used": bool(state.get("fallback_used", False)),
            "fallback_reason": state.get("fallback_reason"),
            "report": state.get("report"),
            "trace": state.get("trace", []),
            "validation_warnings": state.get("validation_warnings", []),
            "guide_passages": state.get("guide_passages", []),
        }
