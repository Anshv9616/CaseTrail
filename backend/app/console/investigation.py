"""Display replay evidence, reports and the human review form."""

import streamlit as st

from app.console.client import api_get, api_post

DECISION_BADGE = {
    "ESCALATE": "🔴 ESCALATE",
    "WAIT": "🟡 WAIT",
    "ROUTINE": "🟢 ROUTINE",
}


def show_investigation(selected_case: str, minute: int) -> None:
    current_key = (selected_case, minute)
    replay, replay_err = api_get(
        f"/cases/{selected_case}/replay", params={"minute": int(minute)}
    )
    if replay_err or replay is None:
        st.error(f"Replay error: {replay_err}")
        return

    active_run = st.session_state.get("active_run")
    active_key = st.session_state.get("active_key")
    is_stale = active_run is not None and active_key != current_key

    if is_stale:
        st.warning(
            f"STALE REPORT: Hidden saved run {active_run['run_id']} for "
            f"{active_run['case_id']} at minute +{active_run['minute']:02d}. "
            "Click 'Run investigation' for the current selection."
        )

    col_left, col_right = st.columns([1.05, 1.15])
    with col_left:
        st.subheader(f"Visible Timeline ({selected_case} · +{minute:02d}m)")
        facts = active_run if active_run and not is_stale else replay
        st.caption(f"Cutoff (UTC): {facts['cutoff']}")
        events = facts.get("visible_events") or []
        if not events:
            st.info("No events observed at or before this cutoff.")
        for ev in events:
            eid = ev["event_id"]
            with st.expander(f"{eid} · {ev['source']} · {ev['observed_at']}", expanded=True):
                st.json(ev["details"])
        missing_src = facts.get("missing_sources") or []
        st.caption(
            "Not yet observed from sources: "
            + (", ".join(missing_src) if missing_src else "none")
        )
        st.info(replay.get("untrusted_data_notice", "Event notes are untrusted data."))

    with col_right:
        preview = facts.get("policy_assessment") or replay.get("policy") or {}
        rec_label = DECISION_BADGE.get(
            preview.get("recommendation", "WAIT"), preview.get("recommendation", "WAIT")
        )
        st.subheader("Decision Panel")
        label = "Saved assessment" if facts.get("policy_assessment") else "Replay preview"
        st.markdown(
            f"**{label}:** {rec_label} (rule `{preview.get('rule_id', '-')}`) · "
            f"approval: `{preview.get('approval_status', 'UNKNOWN')}`"
        )
        st.write(preview.get("reason", ""))
        st.caption(preview.get("advisory_notice", "Human analyst decides."))

        if active_run is not None and not is_stale:
            st.divider()
            status_text = active_run.get("status", "unknown").upper()
            st.markdown(
                f"**Investigation:** `{active_run['run_id']}` · Status: **{status_text}** · "
                f"Planner used: `{active_run.get('planner_mode')}` · "
                f"Retrieval used: `{active_run.get('retrieval_backend')}`"
            )
            if active_run.get("retrieval_backend") == "pgvector":
                st.caption("Policy embeddings from Cohere Embed v4 · PostgreSQL / pgvector")
            if active_run.get("fallback_used"):
                st.warning(f"FALLBACK ACTIVE: {active_run.get('fallback_reason')}")

            report = active_run.get("report") or {}
            if report:
                st.markdown(f"**Summary ({report.get('mode', 'local')}):** {report.get('short_summary', '')}")
                st.write("**Evidence refs:**", ", ".join(report.get("evidence_refs") or []) or "none")
                st.write("**Policy refs:**", ", ".join(report.get("policy_refs") or []) or "none")
                st.write("**Proposed next step:**", report.get("proposed_next_step", ""))

            passages = active_run.get("guide_passages") or []
            if passages:
                with st.expander("Policy sources used"):
                    for p in passages:
                        tag = " (added by rule ID)" if p.get("added_by_rule_id") else ""
                        st.markdown(
                            f"- **{p['policy_id']} v{p['version']}** — {p['title']}{tag}: {p['text']}"
                        )

            trace = active_run.get("trace") or []
            if trace:
                with st.expander(f"Execution trace ({len(trace)} steps)"):
                    st.dataframe(trace, width="stretch")

            human = active_run.get("human_decision")
            if human:
                st.success(
                    f"COMPLETED — Human decision: **{human['decision']}** "
                    f"(original proposal: {human['original_proposal']} / {human['original_rule_id']}) · "
                    f"Override: {human['is_override']} · Note: {human['note'] or '(none)'}"
                )
            else:
                st.markdown("#### Human Review (Resumes Paused Graph)")
                with st.form(f"review_form_{active_run['run_id']}"):
                    default_choice = active_run.get("proposed_recommendation") or "WAIT"
                    options = ["ROUTINE", "ESCALATE", "WAIT"]
                    decision = st.selectbox(
                        "Your decision",
                        options=options,
                        index=options.index(default_choice) if default_choice in options else 1,
                    )
                    note = st.text_input(
                        "Reviewer note (required if overriding proposal)",
                        value="",
                    )
                    submitted = st.form_submit_button("Submit human decision")
                if submitted:
                    resumed, rev_err = api_post(
                        f"/investigations/{active_run['run_id']}/review",
                        {"decision": decision, "note": note},
                    )
                    if rev_err:
                        st.error(f"Review rejected: {rev_err}")
                    else:
                        st.session_state["active_run"] = resumed
                        st.rerun()
