"""Streamlit controls and investigation session state."""

import streamlit as st

from app.console.client import api_get, api_post
from app.console.history import show_history
from app.console.investigation import show_investigation

SHORTCUT_MINUTES = (0, 2, 6, 12)


def main() -> None:
    st.set_page_config(page_title="CaseTrail — Agentic AI Security Investigation Platform", layout="wide")
    st.title("CaseTrail — Agentic AI Security Investigation Platform")
    st.caption(
        "Synthetic alerts only · Evidence and policy citations · Human review required"
    )

    health, health_err = api_get("/health")
    if health_err:
        st.error(f"OFFLINE API: {health_err}")
        st.code(
            ".venv\\Scripts\\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000",
            language="powershell",
        )
        return

    cases, cases_err = api_get("/cases")
    if cases_err or not cases:
        st.error(f"Could not load cases: {cases_err or 'No cases returned.'}")
        return

    case_ids = [c["case_id"] for c in cases]
    case_titles = {c["case_id"]: c["title"] for c in cases}

    st.session_state.setdefault("replay_minute", 2)
    st.session_state.setdefault("active_run", None)
    st.session_state.setdefault("active_key", None)

    # Restore both controls before their widgets are constructed.
    restore = st.session_state.pop("restore_selection", None)
    if restore:
        st.session_state["selected_case"], st.session_state["replay_minute"] = restore

    with st.sidebar:
        st.header("Controls")
        selected_case = st.selectbox(
            "Case",
            options=case_ids,
            key="selected_case",
            format_func=lambda cid: f"{cid} — {case_titles[cid]}",
        )

        st.write("Replay shortcuts")
        cols = st.columns(4)
        for col, shortcut in zip(cols, SHORTCUT_MINUTES):
            if col.button(f"{shortcut}m", key=f"shortcut_{shortcut}"):
                st.session_state["replay_minute"] = shortcut

        minute = st.slider(
            "Replay minute",
            min_value=0,
            max_value=240,
            step=1,
            key="replay_minute",
        )

        planner_mode = st.selectbox(
            "Planner mode", options=["local", "groq"],
            index=int(health.get("default_planner_mode") == "groq"),
        )
        retrieval_backend = st.selectbox(
            "Policy retrieval", options=["keyword", "pgvector"],
            index=int(health.get("default_retrieval_backend") == "pgvector"),
        )
        if retrieval_backend == "pgvector":
            st.caption("Cohere Embed v4 sends the synthetic policy query to Cohere. "
                       "PostgreSQL searches the stored vectors.")

        run_clicked = st.button("Run investigation", type="primary", width="stretch")
        st.divider()
        st.caption(
            f"API: ONLINE · Groq configured: {health.get('groq_configured')} · "
            f"pgvector configured: {health.get('pgvector_configured')}"
        )

    current_key = (selected_case, int(minute))
    if run_clicked:
        with st.spinner("Running bounded LangGraph investigation..."):
            run_data, run_err = api_post(
                "/investigations",
                {
                    "case_id": selected_case,
                    "minute": int(minute),
                    "planner_mode": planner_mode,
                    "retrieval_backend": retrieval_backend,
                },
            )
        if run_err:
            st.error(f"Run failed: {run_err}")
        else:
            st.session_state["active_run"] = run_data
            st.session_state["active_key"] = current_key

    tab_console, tab_history = st.tabs(["Investigation Console", "Review History"])

    with tab_console:
        show_investigation(selected_case, minute)
    with tab_history:
        show_history()
