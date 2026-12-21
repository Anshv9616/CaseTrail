"""Day 4 tests: time-aware policy retrieval, backfill flag, and 10-query eval."""

from __future__ import annotations

from datetime import datetime, timezone

from app.retrieval import (
    active_policies_at,
    evaluate_keyword_retrieval,
    retrieve_policies,
)

JAN_CUTOFF = datetime(2026, 1, 1, 9, 12, 0, tzinfo=timezone.utc)
JUL_CUTOFF = datetime(2026, 7, 1, 9, 12, 0, tzinfo=timezone.utc)


def test_future_policy_version_never_leaks_before_effective_date() -> None:
    jan_docs = {doc.policy_id: doc for doc in active_policies_at(JAN_CUTOFF)}
    assert jan_docs["P3"].version == "1.0"
    assert "FUTURE_VERSION_V2" not in jan_docs["P3"].text

    jul_docs = {doc.policy_id: doc for doc in active_policies_at(JUL_CUTOFF)}
    assert jul_docs["P3"].version == "2.0"
    assert "FUTURE_VERSION_V2" in jul_docs["P3"].text

    res = retrieve_policies("FUTURE_VERSION_V2 50 files", JAN_CUTOFF)
    for passage in res.passages:
        assert "FUTURE_VERSION_V2" not in passage["text"]
        assert passage["version"] == "1.0"


def test_empty_query_returns_no_raw_hits_and_backfills_decisive_rule() -> None:
    empty = retrieve_policies("   ", JAN_CUTOFF, required_policy_id=None)
    assert empty.raw_hit_count == 0
    assert empty.passages == []
    assert empty.added_by_rule_id is False

    backfilled = retrieve_policies("zzzznonexistent", JAN_CUTOFF, required_policy_id="P3")
    assert backfilled.raw_hit_count == 0
    assert backfilled.added_by_rule_id is True
    assert len(backfilled.passages) == 1
    assert backfilled.passages[0]["policy_id"] == "P3"
    assert backfilled.passages[0]["added_by_rule_id"] is True


def test_keyword_retrieval_10_query_eval_reports_raw_hits_honestly() -> None:
    report = evaluate_keyword_retrieval()
    assert report["total"] == 10
    assert report["top1_hits"] >= 8
    assert report["top3_hits"] >= 9
    assert len(report["results"]) == 10
    for row in report["results"]:
        assert "expected" in row
        assert "got" in row
        assert isinstance(row["top1_hit"], bool)
        assert isinstance(row["top3_hit"], bool)
