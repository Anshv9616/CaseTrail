"""Per-graph dependencies kept outside persisted state."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.cases import replay_case
from app.graph.state import InvestigationState
from app.graph.tools import build_case_tools
from app.integrations.groq import build_groq_chat_model
from app.retrieval import PgVectorPolicyAdapter, keyword_search_policies
from app.schemas import ReplayPacket
from app.storage.events import EventRepository


@dataclass(frozen=True)
class GraphRuntime:
    fixture_path: Path
    prior_path: Path
    policy_path: Path
    repository: EventRepository | None
    llm_override: Any | None
    pgvector_adapter: PgVectorPolicyAdapter | None

    def packet(self, state: InvestigationState) -> ReplayPacket:
        if self.repository is not None:
            return self.repository.replay(state["case_id"], state["minute"])
        return replay_case(state["case_id"], state["minute"], fixture_path=self.fixture_path)

    def packet_and_tools(self, state: InvestigationState) -> tuple[ReplayPacket, dict[str, Any]]:
        packet = self.packet(state)
        policy_fn = lambda q: keyword_search_policies(  # noqa: E731
            q, packet.cutoff, policy_path=self.policy_path
        )
        tools = build_case_tools(
            packet,
            prior_path=self.prior_path,
            policy_search_fn=policy_fn,
        )
        return packet, {t.name: t for t in tools}

    def resolve_llm(self, state: InvestigationState) -> tuple[Any | None, str | None]:
        if self.llm_override is not None:
            return self.llm_override, None
        if state.get("planner_mode") == "groq":
            return build_groq_chat_model()
        return None, None
