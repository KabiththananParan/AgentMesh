import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Bot,
  CircleCheck,
  CircleX,
  Clock3,
  ListTodo,
  Network,
  RefreshCw,
  Server,
  Workflow,
} from "lucide-react";

import { api, readableError } from "@/api/client";
import type {
  Agent,
  ExecutionRun,
  HealthResponse,
  Task,
} from "@/api/types";
import type { PageKey } from "@/components/AppShell";
import {
  Button,
  EmptyState,
  ErrorPanel,
  LoadingPanel,
  MetricCard,
  StatusPill,
} from "@/components/ui";
import { formatRelative } from "@/lib/format";

interface ActivityItem {
  id: string;
  title: string;
  detail: string;
  status: string;
  at: string;
  destination: PageKey;
}

export function DashboardView({
  onNavigate,
}: {
  onNavigate: (page: PageKey) => void;
}) {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [executions, setExecutions] = useState<ExecutionRun[] | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    const results = await Promise.allSettled([
      api.listAgents(),
      api.listTasks(),
      api.listExecutions(),
      api.health(),
    ]);
    setErrors(
      results
        .filter((result) => result.status === "rejected")
        .map((result) =>
          readableError(
            result.status === "rejected" ? result.reason : undefined,
          ),
        ),
    );
    if (results[0].status === "fulfilled") setAgents(results[0].value);
    if (results[1].status === "fulfilled") setTasks(results[1].value);
    if (results[2].status === "fulfilled") setExecutions(results[2].value);
    if (results[3].status === "fulfilled") setHealth(results[3].value);
    setLoading(false);
  }, []);

  useEffect(() => {
    // The request updates view state only after its API calls settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
    const timer = window.setInterval(() => void refresh(), 30_000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const activeExecutions =
    executions?.filter((run) =>
      ["pending", "running"].includes(run.status),
    ).length ?? null;
  const completedExecutions =
    executions?.filter((run) => run.status === "completed").length ?? 0;
  const failedExecutions =
    executions?.filter((run) => run.status === "failed").length ?? 0;
  const statusCounts = useMemo(() => {
    const counts = {
      running: 0,
      pending: 0,
      completed: 0,
      failed: 0,
      cancelled: 0,
    };
    for (const run of executions ?? []) counts[run.status] += 1;
    return counts;
  }, [executions]);
  const maxStatusCount = Math.max(1, ...Object.values(statusCounts));
  const activity = useMemo(() => {
    const taskItems: ActivityItem[] = (tasks ?? []).map((task) => ({
      id: `task-${task.id}`,
      title: task.title,
      detail: `Task #${task.id}`,
      status: task.status,
      at: task.completed_at ?? task.created_at,
      destination: "tasks",
    }));
    const executionItems: ActivityItem[] = (executions ?? []).map((run) => ({
      id: `execution-${run.id}`,
      title: run.objective,
      detail: `Execution #${run.id}`,
      status: run.status,
      at: run.updated_at,
      destination: "executions",
    }));
    return [...taskItems, ...executionItems]
      .sort((left, right) => Date.parse(right.at) - Date.parse(left.at))
      .slice(0, 5);
  }, [executions, tasks]);

  function refreshFromUser() {
    setLoading(true);
    void refresh();
  }

  return (
    <div className="view-stack">
      <div className="overview-welcome">
        <div>
          <div className="eyebrow eyebrow--on-dark">AgentMesh network</div>
          <h2>Your agents are ready when you are.</h2>
          <p>
            Monitor the work in flight, review outcomes, and keep every
            assignment accountable.
          </p>
        </div>
        <div className="overview-welcome__graphic" aria-hidden="true">
          <span className="welcome-orbit welcome-orbit--one" />
          <span className="welcome-orbit welcome-orbit--two" />
          <span className="welcome-node welcome-node--center">
            <Network size={20} />
          </span>
          <span className="welcome-node welcome-node--top">
            <Bot size={16} />
          </span>
          <span className="welcome-node welcome-node--right">
            <Workflow size={16} />
          </span>
          <span className="welcome-node welcome-node--bottom">
            <Activity size={16} />
          </span>
        </div>
      </div>

      <div className="section-heading section-heading--with-action">
        <div>
          <h2>Network snapshot</h2>
          <p>Live totals from your authenticated workspace</p>
        </div>
        <Button
          disabled={loading}
          icon={<RefreshCw className={loading ? "spin" : ""} size={15} />}
          onClick={refreshFromUser}
        >
          Refresh
        </Button>
      </div>

      {errors.length > 0 && (
        <ErrorPanel
          message={`Some dashboard data could not be loaded: ${errors.join(" · ")}`}
          onRetry={refreshFromUser}
        />
      )}
      {loading && !agents && !tasks && !executions ? (
        <LoadingPanel label="Connecting to AgentMesh…" />
      ) : (
        <>
          <div className="metric-grid">
            <MetricCard
              helper={
                agents
                  ? `${agents.filter((agent) => agent.status === "active").length} active`
                  : "Agent list unavailable"
              }
              icon={<Bot size={19} />}
              label="Total agents"
              tone="green"
              value={agents?.length ?? "—"}
            />
            <MetricCard
              helper={
                tasks
                  ? `${tasks.filter((task) => ["pending", "planning", "in_progress"].includes(task.status)).length} open`
                  : "Task list unavailable"
              }
              icon={<ListTodo size={19} />}
              label="Total tasks"
              tone="blue"
              value={tasks?.length ?? "—"}
            />
            <MetricCard
              helper="Pending or running · latest 100 runs"
              icon={<Clock3 size={19} />}
              label="Active executions"
              tone="amber"
              value={activeExecutions ?? "—"}
            />
            <MetricCard
              helper={`${failedExecutions} failed · latest 100 runs`}
              icon={<CircleCheck size={19} />}
              label="Completed executions"
              tone="green"
              value={executions ? completedExecutions : "—"}
            />
          </div>

          <div className="dashboard-grid">
            <section className="surface-card execution-overview">
              <div className="section-heading">
                <div>
                  <h2>Execution status</h2>
                  <p>
                    {executions
                      ? `${executions.length} recent runs · latest 100`
                      : "Execution data unavailable"}
                  </p>
                </div>
                <button
                  className="subtle-link"
                  onClick={() => onNavigate("executions")}
                  type="button"
                >
                  All executions <ArrowRight size={15} />
                </button>
              </div>
              {executions && executions.length === 0 ? (
                <EmptyState
                  description="Start a planner run to see execution activity here."
                  icon={<Workflow size={22} />}
                  title="No executions yet"
                  action={
                    <Button
                      onClick={() => onNavigate("executions")}
                      variant="primary"
                    >
                      Create a run
                    </Button>
                  }
                />
              ) : (
                <div className="status-chart">
                  {(
                    [
                      ["running", "Running", "var(--chart-blue)"],
                      ["pending", "Pending", "var(--chart-sky)"],
                      ["completed", "Completed", "var(--chart-green)"],
                      ["failed", "Failed", "var(--chart-red)"],
                      ["cancelled", "Cancelled", "var(--chart-gray)"],
                    ] as const
                  ).map(([key, label, color]) => (
                    <div className="status-chart__row" key={key}>
                      <span className="status-chart__label">{label}</span>
                      <div
                        aria-label={`${label}: ${statusCounts[key]}`}
                        className="status-chart__track"
                        role="img"
                      >
                        <span
                          className="status-chart__bar"
                          style={{
                            width: `${(statusCounts[key] / maxStatusCount) * 100}%`,
                            backgroundColor: color,
                          }}
                        />
                      </div>
                      <strong>{executions ? statusCounts[key] : "—"}</strong>
                    </div>
                  ))}
                </div>
              )}
              {executions && executions.length > 0 && (
                <div className="chart-footnote">
                  <span>
                    <ArrowUpRight size={14} /> {completedExecutions} completed
                  </span>
                  <span>
                    <ArrowDownRight size={14} /> {failedExecutions} failed
                  </span>
                </div>
              )}
            </section>

            <section className="surface-card activity-card">
              <div className="section-heading">
                <div>
                  <h2>Recent activity</h2>
                  <p>Latest task and execution records</p>
                </div>
                <Activity className="section-icon" size={18} />
              </div>
              {activity.length === 0 ? (
                <EmptyState
                  description="Create a task or start a planned run to begin."
                  icon={<Activity size={22} />}
                  title="Nothing to show yet"
                />
              ) : (
                <ul className="activity-list">
                  {activity.map((item) => (
                    <li key={item.id}>
                      <span className="activity-list__marker">
                        {item.destination === "tasks" ? (
                          <ListTodo size={15} />
                        ) : (
                          <Workflow size={15} />
                        )}
                      </span>
                      <button
                        className="activity-list__copy"
                        onClick={() => onNavigate(item.destination)}
                        type="button"
                      >
                        <strong title={item.title}>{item.title}</strong>
                        <span>
                          {item.detail} · {formatRelative(item.at)}
                        </span>
                      </button>
                      <StatusPill status={item.status} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <div className="system-overview surface-card">
            <span className={`system-overview__icon ${health?.status === "ok" ? "is-online" : ""}`}>
              {health?.status === "ok" ? (
                <Server size={18} />
              ) : (
                <CircleX size={18} />
              )}
            </span>
            <div>
              <strong>AgentMesh API</strong>
              <p>
                {health?.status === "ok"
                  ? "Health endpoint is responding."
                  : health
                    ? `Health endpoint reports: ${health.status}`
                    : "API health could not be confirmed."}
              </p>
            </div>
            <StatusPill status={health?.status === "ok" ? "active" : "failed"} />
          </div>
        </>
      )}
    </div>
  );
}
