import type {
  Agent,
  AgentOutcome,
  AgentReputation,
  AgentWrite,
  AssignmentWrite,
  AutomaticAssignmentWrite,
  ExecutionRun,
  HealthResponse,
  PlannerRequest,
  SecurityEvent,
  Task,
  TaskWrite,
  TokenResponse,
  UserProfile,
} from "@/api/types";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1"
).replace(/\/+$/, "");
export const AUTH_EXPIRED_EVENT = "agentmesh:auth-expired";
export const SESSION_TOKEN_KEY = "agentmesh.access-token";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function getSessionToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(SESSION_TOKEN_KEY);
}

export function setSessionToken(token: string): void {
  window.sessionStorage.setItem(SESSION_TOKEN_KEY, token);
}

export function clearSessionToken(): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
}

export function isTokenExpired(token: string, now = Date.now()): boolean {
  try {
    const encodedPayload = token.split(".")[1];
    if (!encodedPayload) return true;
    const normalized = encodedPayload.replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(window.atob(normalized)) as { exp?: unknown };
    return typeof payload.exp !== "number" || payload.exp * 1000 <= now;
  } catch {
    return true;
  }
}

async function errorMessage(response: Response): Promise<string> {
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "detail" in body) {
    const detail = body.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      const message = Reflect.get(detail, "message");
      if (typeof message === "string") return message;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item) =>
          item && typeof item === "object" && "msg" in item
            ? String(item.msg)
            : "Invalid request",
        )
        .join(". ");
    }
  }
  return `Request failed with status ${response.status}.`;
}

async function request<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    auth?: boolean;
    form?: URLSearchParams;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const headers = new Headers({ Accept: "application/json" });
  const token = options.auth === false ? null : getSessionToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let body: BodyInit | undefined;
  if (options.form) {
    headers.set("Content-Type", "application/x-www-form-urlencoded");
    body = options.form;
  } else if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body,
    signal: options.signal,
    cache: "no-store",
  });

  if (response.status === 401) {
    clearSessionToken();
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  }
  if (!response.ok) {
    throw new ApiError(await errorMessage(response), response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function queryString(params: Record<string, string | number | undefined>) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) query.set(key, String(value));
  }
  const serialized = query.toString();
  return serialized ? `?${serialized}` : "";
}

export const api = {
  login(email: string, password: string): Promise<TokenResponse> {
    return request<TokenResponse>("/auth/login", {
      method: "POST",
      auth: false,
      form: new URLSearchParams({ username: email, password }),
    });
  },
  registerUser(payload: {
    username: string;
    email: string;
    password: string;
  }): Promise<UserProfile> {
    return request<UserProfile>("/users/register", {
      method: "POST",
      auth: false,
      body: payload,
    });
  },
  getMyProfile(): Promise<UserProfile> {
    return request<UserProfile>("/users/me");
  },
  health(): Promise<HealthResponse> {
    return request<HealthResponse>("/health", { auth: false });
  },
  listAgents(): Promise<Agent[]> {
    return request<Agent[]>("/agents/");
  },
  createAgent(payload: AgentWrite): Promise<Agent> {
    return request<Agent>("/agents/register", { method: "POST", body: payload });
  },
  updateAgent(agentId: number, payload: Partial<AgentWrite>): Promise<Agent> {
    return request<Agent>(`/agents/${agentId}`, {
      method: "PATCH",
      body: payload,
    });
  },
  deleteAgent(agentId: number): Promise<void> {
    return request<void>(`/agents/${agentId}`, { method: "DELETE" });
  },
  listTasks(): Promise<Task[]> {
    return request<Task[]>("/tasks/");
  },
  getTask(taskId: number): Promise<Task> {
    return request<Task>(`/tasks/${taskId}`);
  },
  createTask(payload: TaskWrite): Promise<Task> {
    return request<Task>("/tasks/", { method: "POST", body: payload });
  },
  updateTask(taskId: number, payload: Partial<TaskWrite>): Promise<Task> {
    return request<Task>(`/tasks/${taskId}`, {
      method: "PATCH",
      body: payload,
    });
  },
  deleteTask(taskId: number): Promise<void> {
    return request<void>(`/tasks/${taskId}`, { method: "DELETE" });
  },
  assignAgent(taskId: number, payload: AssignmentWrite): Promise<Task> {
    return request<Task>(`/tasks/${taskId}/assignments`, {
      method: "POST",
      body: payload,
    });
  },
  automaticallyAssignAgent(
    taskId: number,
    payload: AutomaticAssignmentWrite,
  ): Promise<Task> {
    return request<Task>(`/tasks/${taskId}/assignments/automatic`, {
      method: "POST",
      body: payload,
    });
  },
  cancelAssignment(taskId: number, assignmentId: number): Promise<unknown> {
    return request<unknown>(
      `/tasks/${taskId}/assignments/${assignmentId}/cancel`,
      { method: "PATCH" },
    );
  },
  cancelTask(taskId: number): Promise<unknown> {
    return request<unknown>(`/tasks/${taskId}/cancel`, { method: "PATCH" });
  },
  listExecutions(limit = 100, offset = 0): Promise<ExecutionRun[]> {
    return request<ExecutionRun[]>(
      `/executions/${queryString({ limit, offset })}`,
    );
  },
  getExecution(executionId: number): Promise<ExecutionRun> {
    return request<ExecutionRun>(`/executions/${executionId}`);
  },
  startPlannedExecution(payload: PlannerRequest): Promise<ExecutionRun> {
    return request<ExecutionRun>("/planner/generate-allocate-and-execute", {
      method: "POST",
      body: payload,
    });
  },
  cancelExecution(executionId: number): Promise<ExecutionRun> {
    return request<ExecutionRun>(`/executions/${executionId}/cancel`, {
      method: "POST",
    });
  },
  recoverExecution(executionId: number): Promise<ExecutionRun> {
    return request<ExecutionRun>(`/executions/${executionId}/recover`, {
      method: "POST",
    });
  },
  retryExecutionStep(
    executionId: number,
    stepId: number,
  ): Promise<ExecutionRun> {
    return request<ExecutionRun>(
      `/executions/${executionId}/steps/${stepId}/retry`,
      { method: "POST" },
    );
  },
  getAgentReputation(agentId: number): Promise<AgentReputation> {
    return request<AgentReputation>(`/reputation/agents/${agentId}`);
  },
  listAgentOutcomes(
    agentId: number,
    limit = 50,
    offset = 0,
  ): Promise<AgentOutcome[]> {
    return request<AgentOutcome[]>(
      `/reputation/agents/${agentId}/outcomes${queryString({
        limit,
        offset,
      })}`,
    );
  },
  listSecurityEvents(limit = 50, offset = 0): Promise<SecurityEvent[]> {
    return request<SecurityEvent[]>(
      `/security/events${queryString({ limit, offset })}`,
    );
  },
};

export function readableError(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
