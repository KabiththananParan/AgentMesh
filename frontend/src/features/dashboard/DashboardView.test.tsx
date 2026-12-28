import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  Agent,
  ExecutionRun,
  HealthResponse,
  Task,
} from "@/api/types";
import type { PageKey } from "@/components/AppShell";
import { api } from "@/api/client";
import { DashboardView } from "@/features/dashboard/DashboardView";

vi.mock("@/api/client", () => ({
  api: {
    listAgents: vi.fn(),
    listTasks: vi.fn(),
    listExecutions: vi.fn(),
    health: vi.fn(),
  },
  readableError: (error: unknown) =>
    error instanceof Error ? error.message : "Request failed",
}));

const agents: Agent[] = [
  {
    id: 1,
    owner_id: 7,
    name: "Analyst",
    description: "Analyzes datasets",
    capabilities: [],
    permissions: [],
    status: "active",
    created_at: "2025-01-01T00:00:00Z",
    identity_fingerprint: null,
    identity_verified_at: null,
    identity_verified: false,
  },
];

const tasks: Task[] = [
  {
    id: 11,
    user_id: 7,
    title: "Review quarterly data",
    description: "Review data",
    status: "in_progress",
    created_at: "2025-01-02T00:00:00Z",
    completed_at: null,
    assignments: [],
  },
];

const executions: ExecutionRun[] = [
  {
    id: 21,
    task_id: 11,
    status: "completed",
    objective: "Create a quarterly report",
    expected_outcome: "A report",
    plan_snapshot: {},
    input_context: {},
    created_at: "2025-01-03T00:00:00Z",
    started_at: "2025-01-03T00:01:00Z",
    completed_at: "2025-01-03T00:02:00Z",
    heartbeat_at: null,
    lease_expires_at: null,
    updated_at: "2025-01-03T00:02:00Z",
    steps: [],
  },
  {
    id: 22,
    task_id: 12,
    status: "failed",
    objective: "Import source data",
    expected_outcome: null,
    plan_snapshot: {},
    input_context: {},
    created_at: "2025-01-04T00:00:00Z",
    started_at: "2025-01-04T00:01:00Z",
    completed_at: "2025-01-04T00:02:00Z",
    heartbeat_at: null,
    lease_expires_at: null,
    updated_at: "2025-01-04T00:02:00Z",
    steps: [],
  },
];

describe("dashboard", () => {
  beforeEach(() => {
    vi.mocked(api.listAgents).mockResolvedValue(agents);
    vi.mocked(api.listTasks).mockResolvedValue(tasks);
    vi.mocked(api.listExecutions).mockResolvedValue(executions);
    vi.mocked(api.health).mockResolvedValue({ status: "ok" } satisfies HealthResponse);
  });

  it("shows statistics from backend records and navigates to execution monitoring", async () => {
    const onNavigate = vi.fn<(page: PageKey) => void>();
    render(<DashboardView onNavigate={onNavigate} />);

    await waitFor(() => {
      expect(screen.getByText("Total agents").closest("article")).toHaveTextContent(
        "1",
      );
      expect(
        screen.getByText("Total tasks").closest("article"),
      ).toHaveTextContent("1");
      expect(screen.getByText("Active executions").closest("article")).toHaveTextContent(
        "0",
      );
      expect(
        screen.getByText("Completed executions").closest("article"),
      ).toHaveTextContent("1");
    });

    fireEvent.click(screen.getByRole("button", { name: /all executions/i }));
    expect(onNavigate).toHaveBeenCalledWith("executions");
    expect(screen.getByText("Review quarterly data")).toBeInTheDocument();
  });
});
