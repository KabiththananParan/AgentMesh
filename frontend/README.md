# AgentMesh Frontend

The AgentMesh web console is a React, TypeScript, Vite, and Tailwind CSS app
that calls the existing authenticated FastAPI API. It does not substitute
mock records for backend data.

## Requirements

- Node.js 22.12 or newer
- npm
- The AgentMesh backend running and reachable from the browser

## Configure and run

From `frontend/`, install the locked dependencies:

```bash
npm ci
```

Copy `.env.example` to `.env.local` and set the backend API base URL:

```env
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

Run the development server:

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The default backend CORS
configuration permits this origin. If the backend runs at a different origin,
configure its CORS allow-list and set `VITE_API_BASE_URL` to that server's
`/api/v1` URL. Vite exposes `VITE_*` variables to browser code; do not put
secrets in them.

Users can sign in with their existing AgentMesh account or register through
the backend registration route. Access tokens are held in tab-scoped
`sessionStorage`; the client clears them on an HTTP 401. The backend remains
the authority for ownership, permissions, capability validation, and all
mutations.

## Available views

- **Overview:** derives agent, task, and execution counts from the existing
  list APIs, displays recent task/execution records, and checks `/health`.
  Execution statistics describe the latest 100 runs because the backend does
  not expose an aggregate dashboard endpoint.
- **Agents:** lists and manages the signed-in user's agents, their declared
  capabilities and permissions, identity verification details, and trust
  scores from the reputation API.
- **Tasks:** creates and edits tasks, lists assignments, supports manual or
  automatic assignment, and exposes assignment/task cancellation and task
  deletion with confirmation.
- **Executions:** launches a planner-created workflow, refreshes execution
  status, inspects step dependencies and persisted outputs, and offers the
  existing cancellation, recovery, and retry APIs with human confirmation for
  consequential controls.
- **Trust & security:** retrieves execution-derived reputation and recent
  outcome records, identity status, and security events visible to the
  authenticated account.

The backend's planner endpoint creates its own task; the frontend does not
pretend that an independently created task can be attached to a planner run.
Identity enrollment is also not exposed because key generation and private-key
retention must happen in a trusted agent environment.

## Validation

```bash
npm test
npm run lint
npm run build
```

`npm run build` runs the strict TypeScript check before creating the Vite
production bundle in `dist/`. To serve that bundle locally:

```bash
npm run preview
```

See the repository [README](../README.md) for backend APIs, worker startup, and
runtime configuration.
