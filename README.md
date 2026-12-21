# CaseTrail

CaseTrail is a local, single-user defensive training simulator for a security analyst. It reconstructs fictional sign-in cases across **identity**, **endpoint**, **helpdesk**, and **storage** records using strict UTC time cutoffs, a bounded LangGraph investigation workflow, time-aware policy retrieval, durable SQLite checkpoints with human-in-the-loop `interrupt()`, a FastAPI backend, and a React and Tailwind CSS investigation console.

- **Synthetic data only:** no real accounts, live log imports, URL scanning, or automated remediation.
- **Human decides:** policy recommendations (`ESCALATE` / `WAIT` / `ROUTINE`) are auditable advisory rules—never incident probabilities. Only the human reviewer decides.
- **Offline by default:** runs completely locally with zero API keys or external database. Optional **Groq** and **pgvector** adapters degrade gracefully to local mode with visible warnings.
- **No custom ML training:** zero classifiers, vectorizers, or training scripts.

## Architecture

```mermaid
flowchart LR
    UI["React console (frontend/src)"] -->|Vite /api proxy| API["FastAPI (backend/app/api/routes.py)"]
    API --> SVC["CaseTrailService (backend/app/graph/service.py)"]
    SVC --> LG["LangGraph StateGraph"]
    LG --> TOOLS["Scoped @tool Callables (backend/app/graph/tools.py)"]
    TOOLS --> REPLAY["Strict UTC Replay (backend/app/storage/events.py)"]
    LG --> POLICY["P1-P5 Rules (backend/app/cases/policy.py)"]
    LG --> RET["Policy retrieval (backend/app/retrieval/search.py)"]
    RET --> KW["Offline keyword search"]
    RET --> CO["Cohere Embed v4 (backend/app/integrations/cohere.py)"]
    CO --> PG[("PostgreSQL + pgvector")]
    REPLAY --> EVENTS[("SQLite synthetic events")]
    LG --> LLM["Local Template / Optional Groq (backend/app/integrations/groq.py)"]
    LG --> CKPT[("checkpoints.db\n(LangGraph SqliteSaver)")]
    SVC --> STORE[("casetrail.db\n(Investigations & Reviews)")]
```

Graph topology:
`START -> initialise -> plan -> lookup -> plan`  
`plan -> assess -> retrieve -> compose -> validate -> review (interrupt) -> finalise -> END`

## Project layout

```text
frontend/
  src/App.jsx        Console state, selection and API actions
  src/api.js         HTTP requests and UTC formatting
  src/components/    Timeline, evidence, assessment, report, dialogs and history
  src/style.css      Tailwind theme and shared styles
  tests/             React workflow tests
  vite.config.js     Local dev server and API proxy
backend/
  app/api/           FastAPI routes and validation
  app/cases/         Replay and policy rules
  app/graph/         LangGraph workflow, planner, tools and review
  app/integrations/  Cohere embeddings and Groq
  app/retrieval/     Keyword and PostgreSQL vector search
  app/storage/       Event storage, snapshots and human decisions
  app/console/       Legacy Streamlit views
  data/              Synthetic fixtures and local SQLite databases
  scripts/           Explicit pgvector setup and evaluation
  tests/             Python tests
.env.example         Template for the private root .env
```

### Where to make changes

| Task | Start here |
|---|---|
| Change a recommendation rule | [cases/policy.py](backend/app/cases/policy.py) |
| Change a replay cutoff | [cases/replay.py](backend/app/cases/replay.py) and [storage/events.py](backend/app/storage/events.py) |
| Follow the investigation from start to review | [graph/service.py](backend/app/graph/service.py) and [graph/workflow.py](backend/app/graph/workflow.py) |
| Change the eligible tool order | [graph/planner.py](backend/app/graph/planner.py) |
| Check citations or wording | [graph/reports.py](backend/app/graph/reports.py) and [graph/reporting.py](backend/app/graph/reporting.py) |
| Change the embedding request or vector query | [integrations/cohere.py](backend/app/integrations/cohere.py) and [retrieval/pgvector.py](backend/app/retrieval/pgvector.py) |
| Modify the decision panel | [Assessment.jsx](frontend/src/components/Assessment.jsx) |
| Change a request body or endpoint | [api/requests.py](backend/app/api/requests.py) and [api/routes.py](backend/app/api/routes.py) |

## Run locally on Windows

Use Python 3.12 and Node.js 20.19+ or 22.12+. Start each terminal at the CaseTrail root. Existing installations can reuse the root virtual environment.

### First install

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd --prefix frontend ci
```

### Terminal 1 — FastAPI

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

### Terminal 2 — React

```powershell
npm.cmd --prefix frontend run dev
```

Open [CaseTrail](http://127.0.0.1:5173/) or the [API reference](http://127.0.0.1:8000/docs). Vite forwards `/api` to port 8000. Store credentials only in the root `.env`. Stop each server with Ctrl+C.

Start at DEMO-B, select 2m and verify WAIT with two records. Return to 12m to see ESCALATE and the P3 citation. For an offline run choose Local rules and Keyword search in Run settings. Run the investigation and open Review decision. Changing the case or minute clears the current packet. Review history restores the original evidence and cutoff.

### Tests and production build from the project root

```powershell
.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

The offline tests use simulated Groq and Cohere responses. Verify live integrations separately with your own credentials and a pgvector-enabled database if you use vector search.

The build creates `frontend/dist`. To serve it locally with the same API proxy use `npm.cmd --prefix frontend run preview`. For the original Streamlit client, run `.venv\Scripts\python.exe -m streamlit run backend/ui.py --server.address 127.0.0.1` from the root.

### Python CLI from the backend folder

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app.cases --case DEMO-B --minute 2
..\.venv\Scripts\python.exe -m app.graph start --case DEMO-B --minute 12 --retrieval keyword --planner local
..\.venv\Scripts\python.exe -m app.graph list
# Substitute the saved run ID before running these commands
..\.venv\Scripts\python.exe -m app.graph status --run-id RUN-XXXXXXXXXX
..\.venv\Scripts\python.exe -m app.graph review --run-id RUN-XXXXXXXXXX --decision ESCALATE --note "Transfer not approved"
```

## Cohere embeddings with PostgreSQL and pgvector

The optional retrieval backend uses [Cohere Embed v4](https://docs.cohere.com/docs/cohere-embed)
with 1,024 float dimensions. The [Embed v2 API](https://docs.cohere.com/reference/embed)
receives policy titles and text as `search_document` during setup. Each vector search
sends one `search_query` containing the synthetic recommendation and rule reason.
This can include a download or sign-in failure count. Reviewer notes, credentials
for PostgreSQL and raw event records stay local. Cohere usage may incur charges.

1. Use a dedicated PostgreSQL database with [pgvector](https://github.com/pgvector/pgvector#installation)
   available on its **server**. For Windows use the extension build matching the
   server version, or a hosted database that supports pgvector. The Python driver
   alone cannot install the server extension. If your role cannot enable `vector`,
   have the database owner enable it before seeding.
2. From the project root, install the driver and create the local configuration file if needed.

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements-pgvector.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

3. Edit `.env` locally. Supply `COHERE_API_KEY` and `DATABASE_URL` using your own
   values. A connection URL has the form `postgresql://user:password@localhost:5432/casetrail`.
   URL-encode special characters in the username or password. Use the provider's TLS settings
   for a hosted server. Keep `.env` private.
4. Explicitly seed the policy database. This command enables the extension if needed,
   creates `casetrail_cohere_policies` with a `vector(1024)` column, then upserts changed
   policies. The six shipped versions fit in one request. Repeating an unchanged seed
   makes zero embedding requests. A previous 384-dimensional table is left intact.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m scripts.setup_pgvector
```

5. Keep the terminal in `backend/` for the CLI commands below. Set `RETRIEVAL_BACKEND=pgvector` in `.env` and restart both processes. Alternatively,
   select pgvector in Run settings or use the explicit CLI flag.
   The backend and any fallback warning are shown on each run. The health endpoint reports
   whether both credentials are present. A successful run with `retrieval_backend` set
   to `pgvector` verifies actual use.

```powershell
..\.venv\Scripts\python.exe -m app.graph start --case DEMO-B --minute 12 --retrieval pgvector
# Optional retrieval evaluation, up to ten additional Cohere queries
..\.venv\Scripts\python.exe -m scripts.setup_pgvector --evaluate
```

The search ranks the latest active version per policy by cosine similarity. The
evaluation uses raw search hits before adding a missing decisive rule and stops if
the vector backend fails. Normal investigations fall back to keyword search with a warning.
To run offline use `RETRIEVAL_BACKEND=keyword` and `PLANNER_MODE=local`.

## Optional Groq planner

Install `langchain-groq`, set `GROQ_API_KEY` and `GROQ_MODEL`, then select
`groq` only if you want to send synthetic evidence and policy passages to Groq.
The model chooses eligible lookups, verified summary wording and citations.
Python fixes the recommendation, unresolved questions and next action. Invalid
output triggers the local template. Groq and Cohere are independently selectable.

## Persistence and recovery

The API and graph seed the SQLite event cache from JSON on startup. Each SQL read
uses a case ID and UTC cutoff. The standalone replay CLI can read the fixtures
directly. New investigation packets include the exact visible events, policy assessment
and retrieval metadata. Earlier archives without a saved snapshot use fixture replay.
If a review write fails after checkpointing, retry the original decision and note.
Conflicting submissions return HTTP 409.
