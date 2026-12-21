# CaseTrail — Agentic AI Security Investigation Platform

CaseTrail helps analysts investigate simulated sign-in alerts. A stateful LangGraph workflow replays the incident at a chosen minute, calls LangChain tools to gather evidence, and retrieves security policies for an evidence-backed report. The analyst can approve or override the recommendation and reopen the case later.

**Core stack** · Python · FastAPI · LangGraph · LangChain · SQLite · React

**Optional AI and vector search** · Groq · Cohere · PostgreSQL · pgvector

[Quick start](#quick-start) · [Investigation workflow](#investigation-workflow) · [API example](#api-example) · [Optional integrations](#optional-integrations) · [Tests](#tests)

## One transfer, three outcomes

A user downloads **127 files**. Should the analyst escalate? Replay these [synthetic cases](backend/data/cases.json) to see why the approval record matters.

| Case at minute 12 | Evidence available to the analyst | Recommendation |
| --- | --- | --- |
| `DEMO-B` | Helpdesk ticket `HD-402` explicitly denies the transfer. | **ESCALATE** · P3 |
| `MISSING-APPROVAL-127` | No matching approval record is available. | **WAIT** · P4 |
| `DEMO-A` | Ticket `HD-401` approves the transfer and no other escalation rule applies. | **ROUTINE** · P5 |

At minute 2 of `DEMO-B`, only the sign-in and managed-device records are visible. The recommendation is **WAIT**. At minute 12, the report cites the denial (`DEMO-B-E03`) and the download (`DEMO-B-E04`). Together they establish why [policy P3](backend/data/policies.json) applies.

## Investigation workflow

```mermaid
flowchart TD
    A["Replay alert at the selected UTC cutoff"] --> B{"LangGraph planner"}
    B -->|More evidence needed| C["Call a read-only LangChain tool"]
    C -->|Update investigation state| B
    B -->|Ready or lookup limit reached| D["Apply policy rules P1–P5"]
    D --> E["Retrieve policies active at the cutoff"]
    E --> F["Compose report and validate citations"]
    F --> G["Pause for analyst review"]
    G -->|Approve or override| H["Save decision and investigation history"]
```

1. **Stateful investigation and tool calling.** The [LangGraph workflow](backend/app/graph/workflow.py) uses conditional routing to select another lookup or move to assessment. The [planner](backend/app/graph/planner.py) can request up to four read-only [tool calls](backend/app/graph/tools.py) for device status, file activity, helpdesk approval and prior cases. Prior cases provide context only.
2. **Policy retrieval and report generation.** The [rules](backend/app/cases/policy.py) compute the recommendation from collected evidence. The retrieval-augmented generation (RAG) pipeline [searches active policies](backend/app/retrieval/search.py) using the recommendation and its rationale. If the decisive rule is missing from the top three results, the pipeline adds it and records that separately.
3. **Evidence validation.** Groq can select eligible tools, report wording and citations. The [validator](backend/app/graph/reports.py) checks evidence IDs against the collected events and policy IDs against retrieved passages. If validation fails, CaseTrail uses a local report template and records the fallback.
4. **Human-in-the-loop approval.** LangGraph pauses with [`interrupt()`](backend/app/graph/review.py). SQLite preserves the checkpoint across restarts. The analyst accepts the recommendation or explains an override. The [service](backend/app/graph/service.py) resumes the same run with `Command(resume=...)` and saves the decision.

CaseTrail runs locally for one analyst. It uses synthetic data only and takes no action on live accounts. The default configuration uses local rules, keyword retrieval and template reports. It needs no API keys or external database.

## Quick start

These commands use Windows PowerShell, Python 3.12 and Node.js 20.19+ or 22.12+. Start each terminal at the repository root. Existing installations can reuse the root virtual environment.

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

1. Choose **DEMO-B** and compare **2m** with **12m**.
2. In **Run settings**, select **Local rules** and **Keyword search** for an offline run.
3. Select **Run investigation** at 12m. Inspect the report and its evidence and policy citations.
4. Open **Review decision** to accept or override the proposal. Use **Review history** to resume a pending review or inspect the original evidence after a decision.

## API example

With FastAPI running, paste this into PowerShell to create a local investigation and inspect its report.

```powershell
$api = "http://127.0.0.1:8000"
$body = @{
    case_id = "DEMO-B"
    minute = 12
    planner_mode = "local"
    retrieval_backend = "keyword"
} | ConvertTo-Json
$run = Invoke-RestMethod -Method Post -Uri "$api/investigations" -ContentType "application/json" -Body $body
$run | Select-Object run_id, status, proposed_recommendation, proposed_rule_id
$run.report
```

The run pauses at `awaiting_review` with `ESCALATE` under `P3`. After inspecting the evidence, submit the decision below to complete this sample run.

```powershell
$review = @{ decision = "ESCALATE"; note = "Transfer denied in HD-402." } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$api/investigations/$($run.run_id)/review" -ContentType "application/json" -Body $review
```

See the [FastAPI routes](backend/app/api/routes.py) for replay, run history and review endpoints.

## Optional integrations

Configure the planner and policy search independently. Copy [`.env.example`](.env.example) to `.env` in the project root if needed. Keep credentials in the ignored `.env` file. Restart FastAPI after changing configuration.

### Groq planning and reporting

```powershell
.venv\Scripts\python.exe -m pip install langchain-groq
```

Set `GROQ_API_KEY` and `GROQ_MODEL` to use a model with tool calling. Select **Groq** in **Run settings** or set `PLANNER_MODE=groq`. The [Groq integration](backend/app/integrations/groq.py) sends synthetic evidence and retrieved policy passages to the model. Python code determines the recommendation, unresolved questions and proposed next step.

### Cohere embeddings with PostgreSQL and pgvector

The optional retrieval backend uses [Cohere Embed v4](https://docs.cohere.com/docs/cohere-embed)
with 1,024 float dimensions. The [Embed v2 API](https://docs.cohere.com/reference/embed)
receives policy titles and text as `search_document` during setup. Each vector search
sends one `search_query` containing the synthetic recommendation and rule reason.
This can include a download or sign-in failure count. CaseTrail excludes reviewer notes,
database credentials and raw event records from Cohere requests. Cohere usage may incur charges.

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
   policies. Repeating an unchanged seed makes zero embedding requests.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m scripts.setup_pgvector
```

5. Keep the terminal in `backend/` for the CLI commands below. Set `RETRIEVAL_BACKEND=pgvector` in `.env` and restart FastAPI. Alternatively,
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

## Persistence and recovery

SQLite stores LangGraph checkpoints in `backend/data/checkpoints.db` and investigation snapshots and reviews in `backend/data/casetrail.db`. PostgreSQL stores policy embeddings when vector search is enabled.

The API and graph seed the SQLite event cache from JSON on startup. Each SQL read
uses a case ID and UTC cutoff. The standalone replay CLI can read the fixtures
directly. New investigation packets include the exact visible events, policy assessment
and retrieval metadata. Earlier archives without a saved snapshot use fixture replay.
If a review write fails after checkpointing, retry the original decision and note.
Conflicting submissions return HTTP 409.

## Command line

Start in the project root to replay and review a case without the web console.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app.cases --case DEMO-B --minute 2
..\.venv\Scripts\python.exe -m app.graph start --case DEMO-B --minute 12 --retrieval keyword --planner local
..\.venv\Scripts\python.exe -m app.graph list
# Substitute the saved run ID before running these commands
..\.venv\Scripts\python.exe -m app.graph status --run-id RUN-XXXXXXXXXX
..\.venv\Scripts\python.exe -m app.graph review --run-id RUN-XXXXXXXXXX --decision ESCALATE --note "Transfer not approved"
```

## Tests

Run the offline tests and build the frontend from the repository root.

```powershell
.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

The offline tests use simulated Groq and Cohere responses. Verify live integrations separately with your own credentials and a pgvector-enabled database if you use vector search.

The build creates `frontend/dist`. To serve it locally with the same API proxy use `npm.cmd --prefix frontend run preview`. For the original Streamlit client, run `.venv\Scripts\python.exe -m streamlit run backend/ui.py --server.address 127.0.0.1` from the root.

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
  app/console/       Alternative Streamlit client
  data/              Synthetic fixtures and local SQLite databases
  scripts/           Explicit pgvector setup and evaluation
  tests/             Python tests
.env.example         Template for the private root .env
```
