"""SQLite storage and cutoff queries for synthetic events."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

from app.cases.replay import build_packet, load_cases
from app.schemas import CaseSummary, Event, ReplayPacket


class EventRepository:
    """Seed synthetic events once at startup and scope each read in SQLite."""

    def __init__(self, conn: sqlite3.Connection, fixture_path: Path):
        self.conn = conn
        cases = load_cases(fixture_path)
        self.cases = {
            c.case_id: CaseSummary(case_id=c.case_id, title=c.title, start_time=c.start_time)
            for c in cases.values()
        }
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS synthetic_events (
                    case_id TEXT NOT NULL, event_id TEXT NOT NULL,
                    observed_at TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(case_id, event_id)
                )
            """)
            # Refresh the fixture cache, never the archived investigation snapshots.
            for case in cases.values():
                conn.execute("DELETE FROM synthetic_events WHERE case_id = ?", (case.case_id,))
                conn.executemany(
                    "INSERT INTO synthetic_events VALUES (?, ?, ?, ?)",
                    [(e.case_id, e.event_id, e.observed_at.isoformat(timespec="microseconds"),
                      e.model_dump_json()) for e in case.events],
                )

    def replay(self, case_id: str, minute: int) -> ReplayPacket:
        if type(minute) is not int or minute < 0:
            raise ValueError("Replay minute must be a non-negative integer.")
        case = self.cases[case_id]
        cutoff = case.start_time + timedelta(minutes=minute)
        rows = self.conn.execute(
            "SELECT payload FROM synthetic_events WHERE case_id = ? AND observed_at <= ? "
            "ORDER BY observed_at, event_id",
            (case_id, cutoff.isoformat(timespec="microseconds")),
        )
        return build_packet(case, minute, [Event.model_validate_json(r[0]) for r in rows])
