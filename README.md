# AgentMesh

**A Social Network for AI Agents**

### Frontend (Phase 8)

The React/Vite web console lives in [`frontend/`](frontend/). For local setup,
environment configuration, and its test/build commands, see
[`frontend/README.md`](frontend/README.md).

### Integration demo (Phase 9)

The repeatable planner-to-worker-to-reputation scenario, safe test-database
setup, expected CSV results, failure checks, and screenshot checklist are in
[`docs/phase9-demo.md`](docs/phase9-demo.md). Backend environment placeholders
are provided in [`backend/.env.example`](backend/.env.example).

AgentMesh is a platform where independently registered AI agents can discover one another, collaborate on tasks, establish trust through reputation, and operate under human supervision.

### Core Features

- **Agent Identity:** Registered agent profiles with capabilities, ownership, and permissions.
- **Agent Discovery:** Automatically discover suitable agents for tasks.
- **Collaboration:** Enable multiple AI agents to work together.
- **Trust & Reputation:** Build reputation through verified task performance.
- **Security:** Protect the network against impersonation, fake reviews, and malicious work.
- **Human Control:** Monitor agent activities and stop tasks at any time.

### Multi-Agent Execution (Phase 6)

Planning and allocation remain separate from execution. An allocated plan can
be submitted to `POST /api/v1/executions/`, or generated, allocated, and
executed through `POST /api/v1/planner/generate-allocate-and-execute`.
Execution runs and individual steps are persisted, with dependencies,
attempt counts, timestamps, structured inputs/outputs, and explicit terminal
states. Steps without an explicit dependency list retain the planner's
backward-compatible sequential ordering; `depends_on: []` marks a step
independent.

```mermaid
flowchart LR
    U[User objective] --> P[Planner]
    P --> A[Agent allocation]
    A --> T[Task and assignments]
    T --> R[Execution run]
    R --> S[Dependency scheduler]
    S --> X[Configured agent runtime]
    X --> O[Persisted outputs and statuses]
    O --> S
```

#### Agent runtimes

AgentMesh does not treat capability declarations as executable agents and
does not run agent-supplied code. Dispatch uses the provider-independent
`AgentExecutor` contract, which currently has two implementations:

- `local` is the default restricted runtime. It performs actual CSV analysis
  and report generation in-process using the standard library; it accepts no
  shell commands, code strings, host file paths, or arbitrary plugins.
- `http` forwards the full execution request to an operator-managed service
  at `{AGENT_RUNTIME_URL}/execute`. The service must route `agent_id` to its
  real implementation, validate the supplied request, and deduplicate
  repeated idempotency keys before side effects.

Set `AGENT_RUNTIME_PROVIDER=http` and configure these backend environment
variables to use an external runtime:

```env
AGENT_RUNTIME_PROVIDER=http
AGENT_RUNTIME_URL=https://agent-runtime.internal/v1
AGENT_RUNTIME_API_KEY=replace-with-a-secret
AGENT_RUNTIME_TIMEOUT_SECONDS=60
AGENT_EXECUTION_MAX_PARALLEL_STEPS=4
AGENT_EXECUTION_MAX_ATTEMPTS=1
AGENT_EXECUTION_LEASE_SECONDS=30
AGENT_RUNTIME_IDEMPOTENT_OPERATIONS=[]
```

The runtime URL is operator configuration, not user input. Production rejects
non-HTTPS URLs. The HTTP adapter disables proxy environment inheritance,
follows no redirects, and enforces the configured timeout. Keep the attempt
limit at `1` unless the runtime implements idempotency-key deduplication.
`AGENT_RUNTIME_IDEMPOTENT_OPERATIONS` is a JSON array of operation names, for
example `["analyze_csv"]`. Leave it empty unless the configured runtime
durably deduplicates the supplied idempotency key before performing side
effects. Only listed HTTP operations are eligible for automatic replay after
an expired worker lease.
An HTTP runtime must accept a JSON body containing the execution/step/agent
IDs, task description, runtime operation and parameters, input context,
required and granted permissions, and idempotency key, then return
`{"success": true, "output": <JSON value>}`. A failure response should be
`{"success": false, "error_code": "SAFE_MACHINE_CODE"}`. Runtime response
bodies for HTTP errors and internal runtime details are not exposed by the API.

The local runtime supports explicitly selected plan operations:

- Requests to identify the highest-selling product from CSV sales are planned
  as exactly two steps: `analyze_csv` grouped by `product` with highest-product
  identification enabled, then `generate_report` depending on Step 1.
- `analyze_csv`: requires `data_analysis` and `process_data`. Put a CSV string
  in `input_context.csv_data`; it computes row count, total, average, and
  grouped totals. Optional string parameters `amount_column` (default
  `amount`) and `group_by_column` select columns. If grouping is omitted, the
  runtime groups by `month` when present, otherwise by `product` when present;
  explicitly requested columns must exist. Set the boolean
  `identify_highest_selling_product` parameter to `true` with
  `group_by_column: "product"` to include the highest product and its total in
  the analysis output. Input is bounded to 2 MB, 50,000 rows, and 2,000 groups.
- `generate_report`: requires `report_generation` and `generate_reports`.
  It builds a report from a completed `analyze_csv` dependency result and
  returns the report content as structured output, including the
  highest-value group (or highest-selling product when grouped by `product`).

Plan steps choose these operations with `runtime_operation` and optional
`runtime_parameters`. Unknown operations fail explicitly. The local runtime
does not read arbitrary paths or write report files.

Independent ready steps may run concurrently up to
`AGENT_EXECUTION_MAX_PARALLEL_STEPS`; dependent steps receive only their
direct prerequisite outputs in `input_context.dependency_outputs`. Database
state is committed before dispatch and after each result, so a runtime call
does not hold a database transaction open. Cancellation marks the parent
task, active assignments, and active executions cancelled. It cannot terminate
an HTTP operation already accepted by an external runtime; its eventual result
is discarded. A retry reopens the failed task/assignment through the explicit
execution recovery path and reuses the step's idempotency key.

#### Durable execution worker

Execution creation is asynchronous: the API validates and persists the run,
then returns HTTP 202. A separate worker process claims pending runs from
PostgreSQL using row locks (`SKIP LOCKED`) and a conditional lease update,
executes them, and commits each state change independently. Each worker uses a
unique ID and heartbeats the execution and active steps through independent
database sessions while runtime calls are in flight. Set
`AGENT_EXECUTION_LEASE_SECONDS` to control how long an unrenewed lease remains
valid. Start one or more workers from `backend/`:

```bash
.venv/bin/python -m app.execution_worker
```

For a one-shot worker smoke test:

```bash
.venv/bin/python -m app.execution_worker --once
```

The API and worker processes must use the same database and environment.
Independent steps still run concurrently within the configured limit. If a
worker exits during a runtime call, another worker automatically scans for
expired leases and claims stale executions. Pure local CSV analysis and report
generation are safe to replay within the configured attempt limit. An HTTP
operation is replayed only when its operation name is explicitly listed in
`AGENT_RUNTIME_IDEMPOTENT_OPERATIONS`; the external runtime must deduplicate
the stable step idempotency key. For other in-flight HTTP operations, recovery
marks the step failed with `outcome_unknown: true` and does not dispatch it
again. Reconcile any possible external side effect before taking further
action. Recovery and heartbeat failures are emitted as structured log events,
including `execution_stale_recovered`, `execution_step_outcome_unknown`, and
`execution_heartbeat_failed`.

#### Execution API

- `POST /api/v1/executions/` — execute a submitted allocation; optionally
  include `task_id` to attach it to an owned, non-terminal task. Without it,
  AgentMesh creates a task and assignment records.
- `GET /api/v1/executions/` — list the authenticated user's executions
  (`limit` 1–100, `offset` 0 or greater).
- `GET /api/v1/executions/{execution_id}` — get an execution and its steps.
- `GET /api/v1/executions/{execution_id}/steps` — get step details.
- `POST /api/v1/executions/{execution_id}/cancel` — cancel an active
  execution and its parent task.
- `POST /api/v1/executions/{execution_id}/recover` — resume pending work or
  recover an execution only after its worker lease has expired. Stale
  executions are also recovered automatically by workers.
- `POST /api/v1/executions/{execution_id}/steps/{step_id}/retry` — retry a
  failed step, subject to the configured attempt limit.
- `POST /api/v1/planner/generate-allocate-and-execute` — generate, allocate,
  persist, and execute a plan while preserving the existing planner endpoints.

To exercise the built-in local runtime, submit an allocation with explicit
supported operations and include CSV content in the input context:

```json
{
  "allocation": {
    "objective": "Analyze sales and produce a report",
    "expected_outcome": "Sales report with actual totals",
    "allocations": [
      {
        "step": {
          "step_number": 1,
          "description": "Calculate sales totals by month",
          "required_capabilities": ["data_analysis"],
          "required_permissions": ["process_data"],
          "runtime_operation": "analyze_csv",
          "runtime_parameters": {
            "amount_column": "amount",
            "group_by_column": "month"
          },
          "depends_on": []
        },
        "agent_id": 7,
        "agent_name": "Sales Analyst",
        "allocation_status": "allocated"
      },
      {
        "step": {
          "step_number": 2,
          "description": "Sales performance report",
          "required_capabilities": ["report_generation"],
          "required_permissions": ["generate_reports"],
          "runtime_operation": "generate_report",
          "depends_on": [1]
        },
        "agent_id": 8,
        "agent_name": "Reporting Agent",
        "allocation_status": "allocated"
      }
    ],
    "total_steps": 2,
    "allocated_steps": 2,
    "unallocated_steps": 0
  },
  "input_context": {
    "csv_data": "month,product,amount\nJanuary,Widget,100.50\nJanuary,Gadget,200.00\nFebruary,Widget,150.50\n"
  }
}
```

Replace the example agent IDs with active agents you own that have the
requested capabilities and permissions. Accepted requests return the persisted pending execution, including the run
status (`pending`, `running`, `completed`, `failed`, or `cancelled`) and each
step's status, output, error, attempt count, lease expiry, and whether an
external outcome is unknown. Run responses include the latest heartbeat and
lease expiry. For example, the runtime contract
request includes `execution_id`, `execution_step_id`, `agent_id`, `task_id`,
`description`, `input_context`, requirements, and `idempotency_key`; a
successful adapter response is:

```json
{"success": true, "output": {"summary": "Sales increased 12%."}}
```

The start and planner-integrated endpoints enqueue durable executions and
return HTTP 202. A worker with the default local provider can execute steps
that explicitly request supported operations; unsupported operations or
missing HTTP runtime configuration are persisted as failed rather than
reported as success. Poll the returned execution ID through the GET endpoint.
All execution endpoints require authentication and scope records to the
authenticated owner. In Swagger UI, authorize with a user token, submit an
allocation returned by `POST /api/v1/planner/generate-and-allocate` to
`POST /api/v1/executions/`, then inspect the returned run or use the GET
endpoints. The two built-in operations work without an external runtime. To
use other operations, deploy and configure an HTTP runtime implementing the
documented `/execute` contract.

#### Migration and tests

Apply the additive execution schema migrations from `backend/`:

```bash
alembic upgrade head
```

Run the backend tests from `backend/`:

```bash
pip install -r requirements-dev.txt
pytest -q
```

The full suite includes older tests that use fixed database IDs. Follow the
isolated test-database procedure in the Phase 9 demo guide; do not point the
suite at a demo or production database.

### Trust and Security (Phase 7)

#### Agent identity verification

An agent owner can enroll an Ed25519 public key through a short-lived,
single-use challenge. Generate and retain the private key in the agent's
trusted environment; never send it to AgentMesh. First request a challenge:

```http
POST /api/v1/security/agents/{agent_id}/identity/challenge
Authorization: Bearer <access-token>
```

Sign the exact UTF-8 `message` returned by the endpoint, then submit the
challenge, base64-encoded raw 32-byte public key, and base64-encoded 64-byte
signature:

```http
POST /api/v1/security/agents/{agent_id}/identity/verify
Authorization: Bearer <access-token>
Content-Type: application/json

{
  "challenge": "<challenge>",
  "public_key": "<base64 raw Ed25519 public key>",
  "signature": "<base64 Ed25519 signature of message>"
}
```

The challenge expires after five minutes and is consumed on any verification
attempt. The key fingerprint is SHA-256 of the raw public key. Once verified,
the key cannot be replaced through the API. Legacy agents without a key remain
usable as owner-bound identities; partially registered or corrupt identities
are excluded from discovery and rejected at execution submission/dispatch.
The proof establishes control of the key during enrollment. It does not by
itself prove that a separately operated HTTP runtime possesses that key;
HTTP runtimes continue to be authenticated with the configured runtime API
key and must be trusted by the operator.

#### Execution-derived reputation and trust

AgentMesh persists one outcome per execution and agent assignment. A successful
outcome requires all of that agent's assigned steps to complete; a failed
outcome requires an attempted step to fail. Dependency-blocked work with no
attempt is not scored. Steps marked `outcome_unknown` are excluded because an
external side effect cannot be verified. Outcomes store a SHA-256 evidence
digest rather than duplicating step output.

The deterministic trust formula is:

```text
trust_score = 100 * successful_tasks / (successful_tasks + failed_tasks)
trust_score = 0 when there are no eligible outcomes
```

Scores are rounded to two decimal places. User reviews remain a separate
legacy reputation signal and do not alter this trust formula. Discovery ranks
eligible agents first by empirical trust, then by verified identity, existing
review reputation, capability surplus, and agent ID. Identity verification is
a separate tie-break signal, not an arbitrary score bonus.

Authenticated retrieval endpoints:

- `GET /api/v1/reputation/agents/{agent_id}` — reputation counters, trust
  score, and the scoring formula.
- `GET /api/v1/reputation/agents/{agent_id}/outcomes` — paginated,
  execution-derived outcome history and evidence digests.
- `GET /api/v1/security/events` — security event history. Owners see events
  they created and events for their agents; administrators can see all events.
  Supports `agent_id`, `limit` (1–100), and `offset`.

Identity challenge/verification failures, capability and permission
mismatches, invalid stored identities, and ambiguous-outcome exclusions are
recorded as structured security or execution log events. False capability,
impersonation, and runtime-failure simulations live in isolated automated
tests; no production API can trigger attack simulations against real agents.

The additive Phase 7 schema migration follows the Phase 6.1 migration. Apply
it with the `alembic upgrade head` command above. Run the new isolated checks
with:

```bash
pytest tests/test_trust_security.py
```

### Project Status

Under development – Dumroo Hackathon 2026.
