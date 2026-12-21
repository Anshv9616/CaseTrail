"""Wire the LangGraph nodes, branching and durable checkpoints."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.config import CASES_FIXTURE_PATH, POLICIES_PATH, PRIOR_CASES_PATH
from app.graph.evidence import (
    assess_node,
    initialise_node,
    lookup_node,
    plan_node,
    route_after_plan,
)
from app.graph.reporting import compose_node, retrieve_node, validate_node
from app.graph.review import finalise_node, review_node
from app.graph.runtime import GraphRuntime
from app.graph.state import InvestigationState
from app.retrieval import PgVectorPolicyAdapter
from app.storage.events import EventRepository
from app.storage.investigations import InvestigationStore


def build_investigation_graph(
    *,
    checkpointer: Any | None = None,
    store: InvestigationStore | None = None,
    llm_override: Any | None = None,
    pgvector_adapter: PgVectorPolicyAdapter | None = None,
    fixture_path: Path = CASES_FIXTURE_PATH,
    repository: EventRepository | None = None,
    prior_path: Path = PRIOR_CASES_PATH,
    policy_path: Path = POLICIES_PATH,
):
    """Compile the CaseTrail StateGraph with explicit nodes and conditional edges."""

    deps = GraphRuntime(
        fixture_path=fixture_path,
        prior_path=prior_path,
        policy_path=policy_path,
        repository=repository,
        llm_override=llm_override,
        pgvector_adapter=pgvector_adapter,
    )
    builder = StateGraph(InvestigationState)
    builder.add_node("initialise", partial(initialise_node, deps=deps))
    builder.add_node("plan", partial(plan_node, deps=deps))
    builder.add_node("lookup", partial(lookup_node, deps=deps))
    builder.add_node("assess", partial(assess_node, deps=deps))
    builder.add_node("retrieve", partial(retrieve_node, deps=deps))
    builder.add_node("compose", partial(compose_node, deps=deps))
    builder.add_node("validate", partial(validate_node, deps=deps))
    builder.add_node("review", review_node)
    builder.add_node("finalise", partial(finalise_node, store=store))

    builder.add_edge(START, "initialise")
    builder.add_edge("initialise", "plan")
    builder.add_conditional_edges(
        "plan",
        route_after_plan,
        {"lookup": "lookup", "assess": "assess"},
    )
    builder.add_edge("lookup", "plan")
    builder.add_edge("assess", "retrieve")
    builder.add_edge("retrieve", "compose")
    builder.add_edge("compose", "validate")
    builder.add_edge("validate", "review")
    builder.add_edge("review", "finalise")
    builder.add_edge("finalise", END)

    return builder.compile(checkpointer=checkpointer)
