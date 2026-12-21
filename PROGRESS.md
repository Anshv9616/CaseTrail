# CaseTrail Progress Log

The main UI is now in `frontend/src/`. For the current React and FastAPI launch commands see [README](README.md). Python paths in these notes are relative to `backend/`. Streamlit is the legacy client.

- **Mode:** Switched from `GUIDED` (Days 1–2) to `BUILD_ALL` (Days 3–10)
- **Current status** — Offline workflow and scripted regression tests pass. Live Cohere, deployed pgvector and Groq verification remain open.
- **Environment:** Windows, PowerShell 5.1, `.venv` on Python `3.12.4`

## Installed Package Versions (Verified in `.venv`)
- `pydantic==2.14.4`
- `pytest==9.2.0`
- `python-dotenv==1.2.4`
- `langchain==1.7.1`
- `langchain-core==1.9.6`
- `langgraph==1.3.5`
- `langgraph-checkpoint-sqlite==3.2.0`
- `fastapi==0.168.3`
- `uvicorn==0.58.0`
- `httpx==0.29.0`
- `streamlit==1.68.0`
- `psycopg[binary]==3.3.10`

## Milestone Status (Days 1–10)
1. **Day 1 — Environment, schemas, fixtures, UTC replay CLI:** Complete (`tests/test_replay.py`)
2. **Day 2 — P1–P5 rules, `UNKNOWN` vs `DENIED`, 5 scoped LangChain `@tool` callables:** Complete (`tests/test_policy_tools.py`)
3. **Day 3 — LangGraph `StateGraph`, local planner, lookup budget (`MAX=4`), trace:** Complete (`app/graph/workflow.py`, `tests/test_graph_and_recovery.py`)
4. **Day 4 — Time-aware keyword policy retrieval, future `P3 v2.0` test, backfill flag, 10-query eval:** Complete (`app/retrieval/search.py`, `data/policies.json`, `data/retrieval_eval.json`, `tests/test_retrieval.py`)
5. **Day 5 — Optional Groq planner & grounded report adapter + strict citation validation + fallback:** Complete (`app/graph/planner.py`, `tests/test_llm_fallback.py` — **scripted offline tests, NOT live Groq**)
6. **Day 6 — Real LangGraph `interrupt()`, `Command(resume=...)`, durable SQLite checkpointer (`checkpoints.db`), separate `casetrail.db`, idempotent single-review store, CLI:** Complete (`app/storage/investigations.py`, `app/graph/review.py`, `tests/test_graph_and_recovery.py`)
7. **Day 7 — FastAPI routes (`/health`, `/cases`, `/cases/{id}/replay`, `/investigations`, `/investigations/{id}`, `/investigations/{id}/review`) with `404`/`409`/`422`:** Complete (`app/api/routes.py`, `tests/test_api.py`)
8. **Day 8** — Streamlit AppTest verifies case switching, stale review isolation, history restore and submission against FastAPI TestClient.
9. **Day 9** — Cohere Embed v4 over HTTPX, 1,024-dimensional pgvector storage, time-aware search, explicit idempotent setup and keyword fallback. Live service checks pending.
10. **Day 10** — Regression tests, architecture and local setup instructions updated. The complete daily teaching format remains unfinished.

## Review fixes

- Restrict each model call to eligible evidence tools. Validate summary wording as well as IDs and suppress rejected IDs in warnings.
- Seed synthetic events into SQLite and query by case and cutoff. Store the original review packet and return compact archive rows.
- Reject boolean replay offsets and restore the original investigation on reopening history.
- Checkpointed reviews accept only a matching retry after a failed decision write. Conflicts return 409.

## Actual Verification Results

### Tested Locally (Offline)
- Full offline pytest run with a fresh temporary directory → **60 passed, 0 failed, 0 skipped**.
- Streamlit AppTest used a temporary SQLite store and FastAPI TestClient. The tests used scripted model and Cohere responses.
- Executed the setup SQL twice in temporary PGlite with pgvector and synthetic vectors. Six policy versions remained, each with 1,024 dimensions. Search returned five distinct policies at each cutoff, with P3 v1 in January and P3 v2 in July.
- `..\.venv\Scripts\python.exe -m pip check` passed.
- `py_compile` across `ui.py`, `scripts/setup_pgvector.py`, and all `app/*.py` modules → **exit code 0**
- 10-query keyword retrieval eval (`evaluate_keyword_retrieval()`) → **raw `top1=10/10`, `top3=10/10`** (hand-written queries over a small 5-policy corpus; not a benchmark claim)
- `..\.venv\Scripts\python.exe -m app.graph --help` → **exit code 0** (`start`, `status`, `review`, `list`)
- Verified earlier in Days 1–2: CLI replay for `DEMO-A`, `DEMO-B`, `MISSING-APPROVAL-127`, and negative-minute error exit code `1`.

### Requires External Verification (Not Tested Live Here)
- **Live Groq API (`langchain-groq`):** requires user-supplied `GROQ_API_KEY`, `GROQ_MODEL`, and optional package install.
- **Cohere and PostgreSQL** — The local server needs pgvector or a separate pgvector-enabled database. Set `DATABASE_URL` and `COHERE_API_KEY` in the ignored .env file. See README.md for the setup and optional ten-query evaluation.
- **Browser layout** — Checked React replay, evidence count, policy dialog and history in Edge. The isolated local build reached pending review.

## Notes & What to Practise
- System `py` points to Python 3.14; use `..\.venv\Scripts\python.exe` (Python 3.12.4) for all CaseTrail commands.
- Start React and FastAPI in separate terminals following the README.
- Before interviews, personally run the app, inspect `app/cases/policy.py`, `app/graph/tools.py`, `app/graph/workflow.py`, and `app/api/routes.py`, and complete at least 2–3 practice exercises in `LEARN.md` so you only describe work you personally understand and tested.
