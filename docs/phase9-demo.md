# AgentMesh Phase 9: Integration and Demo

This guide demonstrates the shipped path from user registration through agent
allocation, durable execution, dependency output passing, and trust updates.
The demonstration uses the restricted local CSV/report runtime; it does not
need a Groq key or an external agent runtime.

## Architecture

```mermaid
flowchart LR
    U[Human user] -->|HTTPS / browser| F[React frontend or Swagger]
    F -->|Authenticated API| A[FastAPI]
    A -->|Persist plan, task, assignments, run| DB[(PostgreSQL)]
    W[Durable worker] -->|Claim with lease| DB
    W -->|analyze_csv| L[Restricted local runtime]
    L -->|Persist analysis JSON| DB
    W -->|dependency_outputs| L
    L -->|Persist report JSON| DB
    DB -->|Verified outcomes| R[Reputation and trust]
    F -->|Poll real APIs| A
```

```mermaid
sequenceDiagram
    actor Human
    participant UI as Frontend / Swagger
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Worker
    participant Runtime as Local CSV/report runtime

    Human->>UI: Register two specialized agents
    Human->>UI: Submit objective and CSV input
    UI->>API: POST /planner/generate-allocate-and-execute
    API->>API: Build validated two-step plan
    API->>DB: Save task, assignments, run, and steps
    API-->>UI: 202 Accepted (pending)
    Worker->>DB: Claim pending run and renew lease
    Worker->>Runtime: Analyze CSV as analyst agent
    Runtime-->>Worker: Totals, product groups, top product
    Worker->>DB: Persist Step 1 output
    Worker->>Runtime: Generate report with Step 1 output
    Runtime-->>Worker: Report with highest-selling product
    Worker->>DB: Persist Step 2 and complete run/task
    Worker->>DB: Record verifiable agent outcomes
    UI->>API: Poll execution, reputation, outcomes, and events
    API-->>UI: Persisted results and trust scores
```

## Local setup

Requirements: Python 3.14, PostgreSQL, Node.js 22.12+, and npm.

1. Create a dedicated PostgreSQL database and user for AgentMesh. Do not use a
   production database for this demo.
2. From `backend/`, copy `.env.example` to `.env` and set `DB_HOST`, `DB_PORT`,
   `DB_NAME`, `DB_USER`, `DB_PASSWORD`, and a strong `SECRET_KEY`. Keep `.env`
   local; it is ignored by Git. Leave `AGENT_RUNTIME_PROVIDER=local`.
3. Install and migrate the backend:

   ```bash
   cd backend
   python3.14 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements-dev.txt
   alembic upgrade head
   ```

4. Start the API in a backend terminal:

   ```bash
   cd backend
   . .venv/bin/activate
   uvicorn app.main:app --reload
   ```

   Swagger UI is at `http://localhost:8000/docs`; health is
   `http://localhost:8000/api/v1/health`.
5. Start the durable worker in a second backend terminal using the same
   `.env` and database:

   ```bash
   cd backend
   . .venv/bin/activate
   python -m app.execution_worker
   ```

6. Configure and start the frontend:

   ```bash
   cd frontend
   npm ci
   cp .env.example .env.local
   npm run dev
   ```

   The frontend opens at `http://localhost:3000` and uses
   `VITE_API_BASE_URL=http://localhost:8000/api/v1`.

The recognized highest-selling-product CSV objective is planned locally and
does not call Groq. Other free-form objectives use the Groq planner and need
`GROQ_API_KEY`. The local executor supports only `analyze_csv` and
`generate_report`; it does not run arbitrary code or access host file paths.

## Demonstration scenario

### Register and prepare agents

Create an account from the frontend sign-in page. In **Agents**, register:

| Name | Capability | Permission |
| --- | --- | --- |
| Demo Sales Analyst | `data_analysis` | `process_data` |
| Demo Report Writer | `report_generation` | `generate_reports` |

Use the exact vocabulary shown. The agents must be active and owned by the
signed-in user. Identity enrollment is optional for this local demo; do not
claim an identity key unless the agent actually controls its private key.

The same flow can be driven in Swagger after registering/logging in. Use
`POST /api/v1/users/register` to create the user and
`POST /api/v1/auth/login` with form fields `username=<email>` and
`password=<password>`. Authorize Swagger with the returned bearer token, then
register agents with `POST /api/v1/agents/register`. The agent request shape is:

```json
{
  "name": "Demo Sales Analyst",
  "description": "Calculates sales totals and product performance.",
  "capabilities": ["data_analysis"],
  "permissions": ["process_data"]
}
```

Create the second agent with the report-generation values from the table.

### Submit and monitor the workflow

In the frontend, open **Execution monitoring** → **Launch planned run**.
Submit this objective:

> Analyze CSV sales by product, identify the highest-selling product, and
> generate a report.

Use this JSON input context:

```json
{
  "csv_data": "month,product,amount\nJanuary,Laptop,4000\nJanuary,Phone,1200\nFebruary,Laptop,4000\nFebruary,Tablet,800\nMarch,Headphones,600\n"
}
```

The Swagger equivalent is `POST /api/v1/planner/generate-allocate-and-execute`
with:

```json
{
  "objective": "Analyze CSV sales by product, identify the highest-selling product, and generate a report.",
  "input_context": {
    "csv_data": "month,product,amount\nJanuary,Laptop,4000\nJanuary,Phone,1200\nFebruary,Laptop,4000\nFebruary,Tablet,800\nMarch,Headphones,600\n"
  }
}
```

The API persists and returns a pending run (`202 Accepted`). The separate
worker claims it, executes the analysis, passes the persisted Step 1 output to
the report agent, and completes the run. The frontend refreshes executions
every five seconds; use **Refresh** if needed.

Expected Step 1 results:

```json
{
  "row_count": 5,
  "total": "10600",
  "average": "2120",
  "group_by_column": "product",
  "group_totals": {
    "Headphones": "600",
    "Laptop": "8000",
    "Phone": "1200",
    "Tablet": "800"
  },
  "highest_selling_product": {
    "product": "Laptop",
    "total": "8000"
  }
}
```

Step 2's persisted report must include all four product totals and
`Highest-selling product: Laptop (8000)`. Both agents should have one
successful outcome and a `100.00` trust score after their first verified
execution. The successful scenario should not create a security event.

Inspect the persisted results in the frontend's execution details and Trust &
Security views, or in Swagger:

- `GET /api/v1/executions/` and `GET /api/v1/executions/{execution_id}`
- `GET /api/v1/executions/{execution_id}/steps`
- `GET /api/v1/tasks/{task_id}`
- `GET /api/v1/reputation/agents/{agent_id}`
- `GET /api/v1/reputation/agents/{agent_id}/outcomes`
- `GET /api/v1/agents/discover?required_capabilities=data_analysis&required_permissions=process_data`
- `GET /api/v1/security/events`

### Screenshot checklist

The following captures were taken from the live frontend connected to the
isolated PostgreSQL demo database. Use the expected content below to confirm
each screenshot demonstrates real backend data:

1. `phase9-agent-roster.png` — both specialized agents and their capability and
   permission labels.
2. `phase9-execution-pending.png` — the newly queued run and its two allocated
   steps (capture promptly, before the worker claims it).
3. `phase9-execution-completed.png` — completed run, both step statuses, persisted
   analysis output, dependency link, and report naming Laptop at 8000.
4. `phase9-trust-outcomes.png` — the analyst's successful outcome and trust
   score after execution.
5. `phase9-security-events.png` — authenticated security-event view for the
   account.

Do not edit screenshots to make an execution appear successful. If a pending
run completes before capture, submit a fresh demo run rather than changing
database state.

![Registered demo agents](./phase9-agent-roster.png)

![Queued pending execution](./phase9-execution-pending.png)

![Completed execution with persisted analysis and report](./phase9-execution-completed.png)

![Trust score and persisted outcome history](./phase9-trust-outcomes.png)

![Authenticated security events view](./phase9-security-events.png)

## Failure, recovery, and security checks

Use a separate disposable test database for the full backend suite. Several
legacy tests use fixed IDs and `test_task_status_sync.py` commits changes to
Task 5; do not point pytest at a demo or production database.

For repeatable full-suite validation, create an empty PostgreSQL database
named exactly `agentmesh_phase9_test`, migrate it, seed only its legacy test
fixtures, and run pytest from `backend/`:

```bash
cd backend
DB_NAME=agentmesh_phase9_test .venv/bin/alembic upgrade head
DB_NAME=agentmesh_phase9_test .venv/bin/python -m scripts.seed_legacy_test_database
DB_NAME=agentmesh_phase9_test .venv/bin/pytest -q
```

The seed script refuses any other database name and any non-empty fixture
tables. It creates only the owner/agent/task/assignment rows required by the
legacy tests.

Targeted adversarial and recovery checks (the execution/trust test fixtures
use isolated in-memory SQLite databases):

```bash
.venv/bin/pytest tests/test_execution_engine.py::test_execution_api_persists_missing_runtime_as_failure
.venv/bin/pytest tests/test_execution_engine.py::test_http_executor_marks_timeout_as_an_unknown_outcome
.venv/bin/pytest tests/test_execution_engine.py::test_restart_recovers_expired_lease_and_retries_safe_local_work
.venv/bin/pytest tests/test_execution_engine.py::test_unknown_http_outcome_is_not_replayed_or_manually_retried
.venv/bin/pytest tests/test_execution_engine.py::test_concurrent_workers_claim_an_execution_only_once
.venv/bin/pytest tests/test_execution_engine.py::test_cancel_execution_cancels_task_assignments_and_steps
.venv/bin/pytest tests/test_trust_security.py::test_false_capability_claim_is_blocked_and_audited
.venv/bin/pytest tests/test_trust_security.py::test_identity_proof_rejects_impersonation_and_records_event
```

These tests simulate missing runtimes, timeouts, worker interruption, expired
leases, ambiguous external results, duplicate claims, cancellation, false
capability claims, and impersonation without modifying demo executions or
calling an external agent runtime. An HTTP runtime is not deployed by this
repository; its timeout and failure behavior is validated with a deterministic
mock transport.

Frontend checks from `frontend/`:

```bash
npm test
npm run lint
npm run build
```

## Known limitations

- The local runtime only implements bounded CSV analysis and report
  generation. Other operations need a separately deployed HTTP runtime.
- The HTTP adapter contract is implemented, but this repository does not ship
  an external runtime service or prove a production runtime's idempotency.
- The frontend dashboard derives counts from existing list APIs and is limited
  to the latest 100 executions; there is no aggregate analytics endpoint.
- An external runtime that accepted a request but timed out has an
  `outcome_unknown` result and is not automatically replayed unless the
  operator explicitly configures idempotent operations.
