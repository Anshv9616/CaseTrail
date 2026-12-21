"""SQLite store for investigation metadata, accepted reviews, and audit records.

Uses a separate SQLite file from LangGraph checkpoints (`checkpoints.db`) so
workflow resume state and human-decision archive remain cleanly decoupled.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import STORE_DB_PATH


class DuplicateReviewError(Exception):
    """Raised when attempting to submit a second accepted review for a run."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class InvestigationStore:
    """Thread-safe-enough single-process SQLite store with idempotent review writes."""

    def __init__(self, db_path: Path = STORE_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA foreign_keys=ON;")
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS investigations (
                run_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                minute INTEGER NOT NULL,
                cutoff TEXT NOT NULL,
                status TEXT NOT NULL,
                planner_mode TEXT NOT NULL,
                retrieval_backend TEXT NOT NULL,
                proposed_recommendation TEXT,
                proposed_rule_id TEXT,
                fallback_used INTEGER NOT NULL DEFAULT 0,
                fallback_reason TEXT,
                report_json TEXT,
                trace_json TEXT,
                validation_warnings_json TEXT,
                guide_passages_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reviews (
                run_id TEXT PRIMARY KEY,
                original_proposal TEXT NOT NULL,
                original_rule_id TEXT NOT NULL,
                decision TEXT NOT NULL,
                note TEXT NOT NULL,
                is_override INTEGER NOT NULL,
                reviewed_at TEXT NOT NULL,
                FOREIGN KEY (run_id) REFERENCES investigations(run_id)
            );
            """
        )
        columns = {r[1] for r in self.conn.execute("PRAGMA table_info(investigations)")}
        if "packet_json" not in columns:
            self.conn.execute("ALTER TABLE investigations ADD COLUMN packet_json TEXT")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def upsert_investigation(self, record: dict[str, Any]) -> None:
        """Create or update an investigation snapshot without touching accepted reviews."""
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO investigations (
                run_id, case_id, minute, cutoff, status, planner_mode,
                retrieval_backend, proposed_recommendation, proposed_rule_id,
                fallback_used, fallback_reason, report_json, trace_json,
                validation_warnings_json, guide_passages_json, created_at, updated_at, packet_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                status = excluded.status,
                planner_mode = excluded.planner_mode,
                retrieval_backend = excluded.retrieval_backend,
                proposed_recommendation = excluded.proposed_recommendation,
                proposed_rule_id = excluded.proposed_rule_id,
                fallback_used = excluded.fallback_used,
                fallback_reason = excluded.fallback_reason,
                report_json = excluded.report_json,
                trace_json = excluded.trace_json,
                validation_warnings_json = excluded.validation_warnings_json,
                guide_passages_json = excluded.guide_passages_json,
                packet_json = COALESCE(investigations.packet_json, excluded.packet_json),
                updated_at = excluded.updated_at
            """,
            (
                record["run_id"],
                record["case_id"],
                int(record["minute"]),
                record["cutoff"],
                record["status"],
                record["planner_mode"],
                record["retrieval_backend"],
                record.get("proposed_recommendation"),
                record.get("proposed_rule_id"),
                int(bool(record.get("fallback_used", False))),
                record.get("fallback_reason"),
                json.dumps(record.get("report")) if record.get("report") is not None else None,
                json.dumps(record.get("trace", [])),
                json.dumps(record.get("validation_warnings", [])),
                json.dumps(record.get("guide_passages", [])),
                record.get("created_at", now),
                now,
                json.dumps(record["packet"]) if "packet" in record else None,
            ),
        )
        self.conn.commit()

    def record_review_once(
        self,
        *,
        run_id: str,
        original_proposal: str,
        original_rule_id: str,
        decision: str,
        note: str,
        reviewed_at: str | None = None,
    ) -> dict[str, Any]:
        """Persist exactly one accepted review per run, preserving original proposal.

        The database rejects duplicates. The graph handles retries by checking
        for a saved decision before attempting an insert.
        """
        ts = reviewed_at or utc_now_iso()
        is_override = int(decision != original_proposal)
        try:
            self.conn.execute(
                """
                INSERT INTO reviews (
                    run_id, original_proposal, original_rule_id,
                    decision, note, is_override, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, original_proposal, original_rule_id, decision, note, is_override, ts),
            )
            self.conn.execute(
                "UPDATE investigations SET status = 'completed', updated_at = ? WHERE run_id = ?",
                (ts, run_id),
            )
            self.conn.commit()
        except sqlite3.IntegrityError as exc:
            self.conn.rollback()
            raise DuplicateReviewError(
                f"Investigation '{run_id}' already has an accepted review."
            ) from exc

        except Exception:
            self.conn.rollback()
            raise

        return {
            "run_id": run_id,
            "original_proposal": original_proposal,
            "original_rule_id": original_rule_id,
            "decision": decision,
            "note": note,
            "is_override": bool(is_override),
            "reviewed_at": ts,
        }

    def get_review(self, run_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM reviews WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "original_proposal": row["original_proposal"],
            "original_rule_id": row["original_rule_id"],
            "decision": row["decision"],
            "note": row["note"],
            "is_override": bool(row["is_override"]),
            "reviewed_at": row["reviewed_at"],
        }

    def get_investigation(self, run_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM investigations WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_dict(row)

    def list_investigations(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """SELECT i.run_id, i.case_id, i.minute, i.cutoff, i.status, i.created_at,
                      i.proposed_recommendation, i.proposed_rule_id,
                      r.decision, r.is_override, r.reviewed_at
               FROM investigations i LEFT JOIN reviews r ON i.run_id = r.run_id
               ORDER BY i.created_at DESC, i.run_id DESC"""
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            decision = item.pop("decision")
            override = item.pop("is_override")
            reviewed_at = item.pop("reviewed_at")
            item["human_decision"] = (
                {"decision": decision, "is_override": bool(override), "reviewed_at": reviewed_at}
                if decision else None
            )
            result.append(item)
        return result

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        review = self.get_review(row["run_id"])
        return {
            "run_id": row["run_id"],
            "case_id": row["case_id"],
            "minute": row["minute"],
            "cutoff": row["cutoff"],
            "status": row["status"],
            "planner_mode": row["planner_mode"],
            "retrieval_backend": row["retrieval_backend"],
            "proposed_recommendation": row["proposed_recommendation"],
            "proposed_rule_id": row["proposed_rule_id"],
            "fallback_used": bool(row["fallback_used"]),
            "fallback_reason": row["fallback_reason"],
            "report": json.loads(row["report_json"]) if row["report_json"] else None,
            "trace": json.loads(row["trace_json"]) if row["trace_json"] else [],
            "validation_warnings": (
                json.loads(row["validation_warnings_json"])
                if row["validation_warnings_json"]
                else []
            ),
            "guide_passages": (
                json.loads(row["guide_passages_json"])
                if row["guide_passages_json"]
                else []
            ),
            **(json.loads(row["packet_json"]) if row["packet_json"] else {}),
            "human_decision": review,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
