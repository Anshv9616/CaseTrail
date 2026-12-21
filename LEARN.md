# CaseTrail Learning Log

The main UI is now in `frontend/src/`. For the current React and FastAPI launch commands see [README](README.md). Python paths in these notes are relative to `backend/`. Streamlit is the legacy client.

## Day 1 — Environment, Typed Schemas & Cutoff Replay

### Concept (Simple English)
Think of **cutoff replay** like time-traveling inside a FastAPI endpoint. When your API receives `GET /cases/DEMO-B/replay?minute=2`, you filter rows with `WHERE observed_at <= cutoff` inside the backend—never send all rows to React and hide the future ones in CSS. That prevents **data leakage**.

**Typed schemas (Pydantic)** are your contract gatekeeper. In `app/schemas.py`, `Event` uses a discriminated union on `source` (`identity`, `endpoint`, `helpdesk`, `storage`) and `extra="forbid"`. If a fixture has a missing timezone, wrong field, or sneaky `verdict` key, loading crashes loudly instead of silently passing bad data to later AI steps.

### Central Function to Read
- `replay_case()` in `app/cases/replay.py`
- `Event` and `CaseFixture` in `app/schemas.py`

### Path of `DEMO-B` at Minute 2
1. CLI parses `--case DEMO-B --minute 2` in `app/cases/__main__.py:main()`.
2. `replay_case("DEMO-B", 2)` calls `load_cases()` which validates `data/cases.json` using `CaseFixture.model_validate()`.
3. `cutoff = 2026-01-01T09:00:00Z + 2 minutes = 09:02:00Z`.
4. Only `DEMO-B-E01` (`09:00Z`) and `DEMO-B-E02` (`09:02Z`) satisfy `observed_at <= cutoff`.
5. `DEMO-B-E03` (`09:06Z`) and `DEMO-B-E04` (`09:12Z`) are dropped before building `ReplayPacket`.
6. `missing_sources` checks the fixed global list `ALL_SOURCES`, returning `["helpdesk", "storage"]` without peeking at future events.

### Optional Coding Exercise (15 min)
Add a `--source` optional filter flag to `app/cases/__main__.py` CLI (e.g., `--source identity`) that filters only already-visible events in `packet.visible_events`—never bypassing the cutoff! Write one test in `tests/test_replay.py` checking `--source helpdesk` at minute 2 returns zero events for `DEMO-B`.

### Failure to Reproduce & Debug Hint
Try running:
```powershell
..\.venv\Scripts\python.exe -m app.cases --case DEMO-B --minute -1
```
**Expected:** exits with code 1 and prints `Error: Replay minute must be a non-negative integer, got -1.`
**Debug hint:** Check the guard at the top of `replay_case()` in `app/cases/replay.py`—notice why we also check `isinstance(minute, bool)` (because in Python `bool` is a subclass of `int`!).

---

## Day 2 — Pure Policy Engine (P1–P5) & Scoped LangChain Tools

### Concept (Simple English)
**Three-valued logic** (`APPROVED`, `DENIED`, `UNKNOWN`) keeps an agent honest. If you store missing helpdesk tickets as `approved = False`, a 127-file download with a *missing* record falsely escalates as *denied*! In `app/cases/policy.py`, only an explicit matching record with `approved=False` becomes `DENIED`; anything absent stays `UNKNOWN`.

**Scoped LangChain `@tool` callables** work like FastAPI dependency injection: the server wraps the already-filtered `ReplayPacket` inside Python closures. Tools like `approval_lookup()` take zero arguments, so an LLM cannot sneak in another `case_id`, a future timestamp, or SQL.

### Central Functions to Read
- `evaluate_policy_from_events()` in `app/cases/policy.py`
- `build_case_tools()` and `make_missing_result()` in `app/graph/tools.py`

### Path of `DEMO-B` Through Day 2 Code
1. **Minute 2:** `approval_lookup()` finds no `helpdesk` event at or before `09:02Z` and returns the exact same `UNKNOWN` marker dict used for a genuinely missing ticket. `evaluate_policy()` sees `minute < 12` and no P1/P2 trigger → `WAIT (P4)`.
2. **Minute 12:** `approval_lookup()` returns `DEMO-B-E03` (`approved=False`), `file_activity()` returns `DEMO-B-E04` (`downloaded_files=127`). `evaluate_policy()` checks P1 (2 < 5), P2 (`managed_device=True`), then matches **P3** → `ESCALATE`, citing `DEMO-B-E03` and `DEMO-B-E04`.

### Optional Coding Exercise (15 min)
Look at `MISSING-APPROVAL-127` at minute 12 (`WAIT / P4` with `missing_evidence=['helpdesk']`). Add a tiny helper test in `tests/test_policy_tools.py` that verifies `DEMO-B` at minute 12 with `downloaded_files=99` returns `ROUTINE (P5)` while `100` returns `ESCALATE (P3)`—and also test `new_location=True` with `managed_device=None` (missing device event) at minute 12 returns `WAIT (P4)` with `"endpoint"` in `missing_evidence`.

### Failure to Reproduce & Debug Hint
Run:
```powershell
..\.venv\Scripts\python.exe -m app.cases --case NO-SUCH-CASE --minute 12
```
**Expected:** exits with code `1` and prints `Error: Unknown case_id 'NO-SUCH-CASE'.`
**Debug hint:** Check `replay_case()` in `app/cases/replay.py` and `main()` in `app/cases/__main__.py`—`KeyError` is caught at the CLI boundary and converted to a clean message with exit code `1` (instead of a raw traceback).

---

## Day 3 — LangGraph `StateGraph`, Local Planner, Budget & Traces

### Concept (Simple English)
Think of a LangGraph `StateGraph` like a flowchart whose nodes are pure Python functions reading and updating a shared typed dictionary (`InvestigationState`). Unlike a giant `while` loop, conditional edges (`route_after_plan`) explicitly decide whether to call another tool (`lookup`) or stop and assess (`assess`). A lookup budget (`MAX_LOOKUP_BUDGET = 4`) plus `recursion_limit = 25` guarantee the loop can never spin forever.

### Path of `DEMO-B` vs `FAMILIAR-SMALL-9`
- **`DEMO-B` (+12):** `initialise` (`E01`, new location, 2 fails) → `device_lookup` (`E02`, managed=True) → `file_activity` (`E04`, 127 >= 100) → `approval_lookup` (`E03`, approved=False) → `assess` (`ESCALATE / P3`).
- **`FAMILIAR-SMALL-9` (+12):** `initialise` (familiar, 0 fails) → `file_activity` (9 < 100) → `assess` (`ROUTINE / P5`). Skips both `device_lookup` and `approval_lookup`!
- **`FIVE-FAILED-ATTEMPTS` (+12):** `initialise` (5 fails) → `assess` (`ESCALATE / P1`). Zero tool calls!

### Practice Exercise
Add a unit test in `tests/test_graph_and_recovery.py` verifying that `DEMO-B` at minute `2` calls only `device_lookup` and `file_activity`, skips approval until a large download is observed, never retries either, and ends with `WAIT / P4`.

---

## Day 4 — Time-Aware Policy Retrieval, Citations & Evaluation

### Concept (Simple English)
Just like events cannot leak from the future, policy documents cannot leak from the future either! `active_policies_at(cutoff)` keeps only the latest version of each `policy_id` with `effective_date <= cutoff`—so `P3 v2.0` (effective June 2026) is invisible in January 2026.

Keyword retrieval uses deterministic token overlap with NO model download. Crucially, `retrieve_policies()` records `raw_hit_policy_ids` *before* backfilling the decisive rule ID (`added_by_rule_id=True`) so evaluation metrics stay honest.

### Practice Exercise
Add two harder paraphrased queries to `data/retrieval_eval.json` (using synonyms that don't appear verbatim in `policies.json`) and check how `top1_hits` changes in `evaluate_keyword_retrieval()`.

---

## Day 5 — Optional Groq Planner & Grounded Report Fallback

### Concept (Simple English)
Never trust raw LLM output inside security workflows. In `app/graph/planner.py` and `app/integrations/groq.py`, the optional Groq model can propose *which* eligible tool to call next and draft a JSON summary, but Python enforces strict guardrails:
1. Only allowed zero-arg tool names (rejects shell/SQL/file tools and duplicate or multiple calls).
2. No premature stop while required checks remain.
3. Every `evidence_ref` and `policy_ref` in the summary is validated against the active snapshot (`_validate_report()`).
4. Any failure, timeout, missing key, or bad citation falls back cleanly to the deterministic local path with `fallback_used=True`.

### Practice Exercise
Add a scripted test in `tests/test_llm_fallback.py` where the LLM returns a valid `evidence_refs` list for `DEMO-B` *except* it omits `DEMO-B-E03`, and assert that `validate_node` rejects it and restores the local template.

---

## Day 6 — Durable `interrupt()`, SQLite Checkpoints & Idempotent Review

### Concept (Simple English)
Human-in-the-loop (HITL) means pausing execution *mid-graph* so a real person can decide. LangGraph's `interrupt()` saves the entire state inside `checkpoints.db` keyed by `thread_id = run_id`. Later—even after restarting Python—`Command(resume=...)` reopens that exact checkpoint and continues into `finalise`.

Because an interrupted node re-runs from the top when resumed, we put the one-time SQLite write (`record_review_once`) **after** the interrupt inside `finalise`, protected by a SQLite `PRIMARY KEY (run_id)` constraint so duplicate reviews are impossible.

### Practice Exercise
Using `..\.venv\Scripts\python.exe -m app.graph`, start two different investigations for `DEMO-B` at minutes `2` and `12`, verify both appear as `awaiting_review` in `list`, override only the first one with a reason, and confirm the second stays pending.

---

## Day 7 — FastAPI Contract & Error Boundaries

### Concept (Simple English)
`app/api/routes.py` wraps `CaseTrailService` inside a FastAPI `lifespan` so the SQLite connections stay open for the lifetime of the server process. Every route validates inputs strictly with Pydantic and maps errors to clean HTTP status codes: `404` unknown case/run, `422` invalid payload or override without reason, `409` duplicate review—never leaking API keys, file paths, or tracebacks.

### Practice Exercise
Run uvicorn, open `http://127.0.0.1:8000/docs` in your browser, start `DEMO-A` at minute 12, submit a review, and re-submit it to see the `409 Conflict` response live in Swagger UI.

---

## Day 8 — Streamlit Console (API-Only Client)

### Concept (Simple English)
Streamlit reruns the entire Python script on every widget click. To keep the views in `app/console/` safe:
1. It talks **only** to FastAPI via `httpx` (never importing `app.graph` or SQLite directly).
2. It starts an investigation **only** when the `Run investigation` button is clicked (never on rerender).
3. Changing the case or minute hides stale reports and disables their review forms. Opening history restores the original case, minute and saved evidence before rendering.

### Practice Exercise (Manual UI Checklist)
1. Start uvicorn (Terminal 1) and Streamlit (Terminal 2).
2. Select `DEMO-B`, click `2m` → confirm preview is `WAIT` and only `E01`/`E02` appear.
3. Click `12m` → confirm `STALE REPORT` warning if an earlier run is loaded, then click **Run investigation** → confirm `ESCALATE / P3`.
4. Override to `ROUTINE` without a note → verify error; add a note → verify completed banner with original proposal preserved.
5. Open **Review History** tab and click **Open** on an older run.

---

## Day 9 — Optional `pgvector` Adapter & Honest Boundaries

### Concept (Simple English)
Cohere Embed v4 turns a policy passage into a 1,024-number vector with `search_document`. The same model embeds a query using `search_query`. PostgreSQL with pgvector selects the newest policy version active at the cutoff, then orders those rows by cosine similarity. Exact facts and human decisions stay in SQLite. The two calls use a pretrained model for inference. Retrieval finds relevant passages and requires no model training. If the service fails, CaseTrail warns the reviewer and uses keyword search.

### Practice Exercise
Read `scripts/setup_pgvector.py` and explain why `CREATE TABLE IF NOT EXISTS` plus `ON CONFLICT ... DO UPDATE` makes seeding non-destructive and idempotent.

---

## Day 10 — Regression, Interview Walkthrough & Study Notes

### 60-Second Interview Pitch
"I built CaseTrail, a local defensive security triage simulator using Python, LangChain tools, LangGraph, FastAPI, SQLite, and Streamlit. Its core problem is preventing data leakage during incident replay: strict UTC cutoff filtering runs on the backend, tools are closure-scoped with zero arguments and identical `UNKNOWN` markers for future vs absent records, and a bounded LangGraph `StateGraph` pauses at `interrupt()` with durable SQLite checkpoints until a human reviewer accepts or overrides the recommendation. Optional Groq and pgvector adapters degrade safely to deterministic local mode with strict citation validation."

### Key Tradeoffs to Remember for Interviews
- **Rule-based P1–P5 vs ML classifier:** transparent, auditable, zero training data required, easy to test boundaries (`4 vs 5`, `99 vs 100`, `missing vs false`).
- **Separate SQLite DBs (`checkpoints.db` vs `casetrail.db`):** cleanly isolates LangGraph internal checkpoint blobs from the queryable audit archive.
- **ID validation ≠ truth proof:** checking `evidence_refs` stops hallucinated/future/cross-case IDs, which is why the UI still displays the raw event records beside any summary.
