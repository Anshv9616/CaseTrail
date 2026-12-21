"""Browse the archive and restore the selected investigation."""

import streamlit as st

from app.console.client import api_get


def show_history() -> None:
    st.subheader("Investigation Archive (Separate from Active Replay Evidence)")
    history, hist_err = api_get("/investigations")
    if hist_err:
        st.error(f"Could not load history: {hist_err}")
    elif not history:
        st.info("No investigations yet. Run one from the sidebar.")
    else:
        for item in history:
            human = item.get("human_decision")
            human_txt = (
                f"{human['decision']} (override={human['is_override']})"
                if human
                else "PENDING REVIEW"
            )
            cols_h = st.columns([3, 1])
            cols_h[0].markdown(
                f"**`{item['run_id']}`** · `{item['case_id']}` +{item['minute']:02d}m "
                f"(cutoff `{item['cutoff']}`, saved `{item['created_at']}`) · Proposed: `{item.get('proposed_recommendation')}` · "
                f"Human: **{human_txt}**"
            )
            if cols_h[1].button("Open", key=f"open_{item['run_id']}"):
                reloaded, reload_err = api_get(f"/investigations/{item['run_id']}")
                if reload_err:
                    st.error(reload_err)
                else:
                    st.session_state["active_run"] = reloaded
                    st.session_state["active_key"] = (reloaded["case_id"], reloaded["minute"])
                    st.session_state["restore_selection"] = st.session_state["active_key"]
                    st.rerun()
