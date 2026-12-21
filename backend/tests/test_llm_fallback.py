"""Day 5 tests: scripted fake model planner & report validation (no network calls).

NOTE: All tests in this file use local scripted stubs — they verify validation
and fallback paths offline and are NOT live Groq inference tests.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from app.cases import replay_case
from app.graph import build_investigation_graph
from app.graph.planner import plan_next_action_with_model
from app.integrations.groq import build_groq_chat_model
from app.graph.tools import build_case_tools


class ScriptedPlannerLLM:
    def __init__(self, responses: list[Any], *, summary_content: str | None = None) -> None:
        self._responses = list(responses)
        self._summary_content = summary_content

    def bind_tools(self, _tools: list[Any]) -> ScriptedPlannerLLM:
        return self

    def invoke(self, _messages: Any) -> Any:
        if self._responses:
            item = self._responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self._summary_content is not None:
            return SimpleNamespace(content=self._summary_content)
        return SimpleNamespace(content="not valid json")


def test_missing_groq_credentials_falls_back_cleanly(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    llm, warning = build_groq_chat_model()
    assert llm is None
    assert warning is not None
    assert "falling back to local mode" in warning


def test_invalid_tool_calls_and_timeout_fall_back_to_local_choice() -> None:
    packet = replay_case("DEMO-B", 12)
    tools = build_case_tools(packet)
    visible_identity = {
        "event_id": "DEMO-B-E01",
        "data": {"new_location": True, "failed_attempts": 2},
    }

    # 1. Unknown/disallowed tool name (e.g. arbitrary shell tool)
    llm_bad_name = ScriptedPlannerLLM(
        [SimpleNamespace(tool_calls=[{"name": "run_shell", "args": {}}])]
    )
    action, used_fb, msg = plan_next_action_with_model(
        llm_bad_name,
        tools,
        visible_identity=visible_identity,
        collected_evidence={},
        attempted_tools=[],
        remaining_budget=4,
    )
    assert action == "device_lookup"
    assert used_fb is True
    assert "disallowed tool" in (msg or "")

    # 2. Multiple tool calls in one step
    llm_multi = ScriptedPlannerLLM(
        [
            SimpleNamespace(
                tool_calls=[
                    {"name": "device_lookup", "args": {}},
                    {"name": "file_activity", "args": {}},
                ]
            )
        ]
    )
    action, used_fb, msg = plan_next_action_with_model(
        llm_multi,
        tools,
        visible_identity=visible_identity,
        collected_evidence={},
        attempted_tools=[],
        remaining_budget=4,
    )
    assert action == "device_lookup"
    assert used_fb is True
    assert "2 tool calls" in (msg or "")

    # 3. Duplicate already-attempted tool
    llm_dup = ScriptedPlannerLLM(
        [SimpleNamespace(tool_calls=[{"name": "device_lookup", "args": {}}])]
    )
    action, used_fb, msg = plan_next_action_with_model(
        llm_dup,
        tools,
        visible_identity=visible_identity,
        collected_evidence={"endpoint": {"event_id": "DEMO-B-E02", "data": {"managed_device": True}}},
        attempted_tools=["device_lookup"],
        remaining_budget=3,
    )
    assert action == "file_activity"
    assert used_fb is True
    assert "repeated" in (msg or "")

    # 4. Premature stop when required checks remain
    llm_early_stop = ScriptedPlannerLLM([SimpleNamespace(tool_calls=[])])
    action, used_fb, msg = plan_next_action_with_model(
        llm_early_stop,
        tools,
        visible_identity=visible_identity,
        collected_evidence={},
        attempted_tools=[],
        remaining_budget=4,
    )
    assert action == "device_lookup"
    assert used_fb is True
    assert "stop early" in (msg or "")

    # 5. Provider timeout exception
    llm_timeout = ScriptedPlannerLLM([TimeoutError("simulated timeout")])
    action, used_fb, msg = plan_next_action_with_model(
        llm_timeout,
        tools,
        visible_identity=visible_identity,
        collected_evidence={},
        attempted_tools=[],
        remaining_budget=4,
    )
    assert action == "device_lookup"
    assert used_fb is True
    assert "TimeoutError" in (msg or "")


def test_graph_rejects_bad_citations_and_falls_back_to_local_template() -> None:
    bad_summary = json.dumps(
        {
            "short_summary": "Looks fine.",
            "evidence_refs": ["DEMO-A-E03", "DEMO-B-E99"],  # cross-case + unknown!
            "policy_refs": ["P99"],  # invalid policy ref!
            "unresolved_questions": [],
            "proposed_next_step": "Close it.",
        }
    )
    # Planner calls valid sequence; composer returns hallucinated citations.
    scripted = ScriptedPlannerLLM(
        [
            SimpleNamespace(tool_calls=[{"name": "device_lookup", "args": {}}]),
            SimpleNamespace(tool_calls=[{"name": "file_activity", "args": {}}]),
            SimpleNamespace(tool_calls=[{"name": "approval_lookup", "args": {}}]),
            SimpleNamespace(tool_calls=[]),
        ],
        summary_content=bad_summary,
    )
    graph = build_investigation_graph(
        checkpointer=InMemorySaver(),
        llm_override=scripted,
    )
    result = graph.invoke(
        {
            "run_id": "RUN-TEST-BAD-CITE",
            "case_id": "DEMO-B",
            "minute": 12,
            "planner_mode": "groq",
            "retrieval_backend": "keyword",
        },
        config={"configurable": {"thread_id": "RUN-TEST-BAD-CITE"}, "recursion_limit": 25},
    )

    assert result["policy_verdict"] == "ESCALATE"
    assert result["policy_rule_id"] == "P3"
    assert result["fallback_used"] is True
    assert result["report"]["mode"] == "local"
    assert result["report"]["validation_fallback"] is True
    assert any("cross-case" in w for w in result["validation_warnings"])
    assert any("unknown or future" in w for w in result["validation_warnings"])
    assert "DEMO-B-E03" in result["report"]["evidence_refs"]
    assert "DEMO-B-E04" in result["report"]["evidence_refs"]
