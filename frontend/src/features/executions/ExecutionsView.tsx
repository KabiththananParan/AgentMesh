import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowRight,
  CheckCircle2,
  Clock3,
  Play,
  RefreshCw,
  RotateCcw,
  Workflow,
  X,
} from "lucide-react";

import { api, readableError } from "@/api/client";
import type { ExecutionRun, ExecutionStatus } from "@/api/types";
import type { AskConfirmation, Notify } from "@/components/actions";
import {
  Button,
  EmptyState,
  ErrorPanel,
  LoadingPanel,
  Modal,
  PageHeader,
  StatusPill,
} from "@/components/ui";
import { formatDate } from "@/lib/format";

const RUN_FILTERS: ("all" | ExecutionStatus)[] = [
  "all",
  "running",
  "pending",
  "completed",
  "failed",
  "cancelled",
];

export function ExecutionsView({
  notify,
  askConfirmation,
}: {
  notify: Notify;
  askConfirmation: AskConfirmation;
}) {
  const [runs, setRuns] = useState<ExecutionRun[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [filter, setFilter] = useState<"all" | ExecutionStatus>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [launchOpen, setLaunchOpen] = useState(false);
  const [actionId, setActionId] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const currentRuns = await api.listExecutions();
      setRuns(currentRuns);
      setSelectedId((current) =>
        current && currentRuns.some((run) => run.id === current)
          ? current
          : (currentRuns[0]?.id ?? null),
      );
      setError(null);
    } catch (requestError) {
      setError(readableError(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // The request updates view state only after its API call settles.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5_000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const visibleRuns = useMemo(
    () =>
      filter === "all" ? runs : runs.filter((run) => run.status === filter),
    [filter, runs],
  );
  const selectedRun = useMemo(
    () => runs.find((run) => run.id === selectedId) ?? null,
    [runs, selectedId],
  );

  function refreshFromUser() {
    setLoading(true);
    void refresh();
  }

  function confirmCancel(run: ExecutionRun) {
    askConfirmation({
      title: `Cancel execution #${run.id}?`,
      description:
        "The execution and parent task will be cancelled. A remote operation already accepted by a runtime may still finish, but its result will not be applied.",
      confirmLabel: "Cancel execution",
      danger: true,
      onConfirm: async () => {
        setActionId(run.id);
        try {
          await api.cancelExecution(run.id);
          notify("Execution cancellation requested.");
          await refresh();
        } catch (requestError) {
          notify(readableError(requestError), "error");
        } finally {
          setActionId(null);
        }
      },
    });
  }

  function confirmRecovery(run: ExecutionRun) {
    askConfirmation({
      title: `Recover execution #${run.id}?`,
      description:
        "Recovery is accepted only for pending work or a run whose worker lease is stale. The backend decides whether each step can be retried safely.",
      confirmLabel: "Recover run",
      onConfirm: async () => {
        setActionId(run.id);
        try {
          await api.recoverExecution(run.id);
          notify("Recovery request accepted.");
          await refresh();
        } catch (requestError) {
          notify(readableError(requestError), "error");
        } finally {
          setActionId(null);
        }
      },
    });
  }

  function confirmRetryStep(run: ExecutionRun, stepId: number) {
    askConfirmation({
      title: `Retry step ${stepId} in execution #${run.id}?`,
      description:
        "The backend enforces the retry limit and will not replay an execution step with an unknown external outcome. Confirm only if the failed operation is ready to run again.",
      confirmLabel: "Retry step",
      onConfirm: async () => {
        if (actionId !== null) return;
        setActionId(run.id);
        try {
          await api.retryExecutionStep(run.id, stepId);
          notify(`Step retry requested for execution #${run.id}.`);
          await refresh();
        } catch (requestError) {
          notify(readableError(requestError), "error");
        } finally {
          setActionId(null);
        }
      },
    });
  }

  return (
    <div className="view-stack">
      <PageHeader
        action={
          <div className="button-row">
            <Button
              disabled={loading}
              icon={<RefreshCw className={loading ? "spin" : ""} size={15} />}
              onClick={refreshFromUser}
            >
              Refresh
            </Button>
            <Button
              icon={<Play size={16} />}
              onClick={() => setLaunchOpen(true)}
              variant="primary"
            >
              Launch planned run
            </Button>
          </div>
        }
        description="Follow durable runs, inspect step outputs, and use backend-supported recovery controls."
        eyebrow="Orchestration"
        title="Execution monitoring"
      />

      {error && <ErrorPanel message={error} onRetry={refreshFromUser} />}
      <div className="execution-filter-row" aria-label="Filter executions">
        {RUN_FILTERS.map((item) => (
          <button
            aria-pressed={filter === item}
            className={`filter-chip ${filter === item ? "filter-chip--active" : ""}`}
            key={item}
            onClick={() => setFilter(item)}
            type="button"
          >
            {item === "all" ? "All runs" : item.replaceAll("_", " ")}
            {item === "all" && <span>{runs.length}</span>}
          </button>
        ))}
        <span className="live-refresh">
          <span /> Refreshes every 5 seconds
        </span>
      </div>

      {loading && runs.length === 0 ? (
        <LoadingPanel label="Loading executions…" />
      ) : runs.length === 0 ? (
        <section className="surface-card">
          <EmptyState
            action={
              <Button
                icon={<Play size={16} />}
                onClick={() => setLaunchOpen(true)}
                variant="primary"
              >
                Launch your first run
              </Button>
            }
            description="A planner-generated run creates the task, assignments, and execution record through the backend."
            icon={<Workflow size={22} />}
            title="No executions yet"
          />
        </section>
      ) : visibleRuns.length === 0 ? (
        <section className="surface-card">
          <EmptyState
            description="Choose another status filter to see other runs."
            icon={<Workflow size={22} />}
            title="No runs match this filter"
          />
        </section>
      ) : (
        <div className="execution-layout">
          <section aria-label="Execution list" className="execution-list surface-card">
            <div className="section-heading">
              <div>
                <h2>Runs</h2>
                <p>{visibleRuns.length} shown · latest 100</p>
              </div>
              <span className="count-chip">{visibleRuns.length}</span>
            </div>
            <div className="execution-list__items">
              {visibleRuns.map((run) => {
                const done = run.steps.filter((step) => step.status === "completed").length;
                const progress =
                  run.steps.length > 0
                    ? Math.round((done / run.steps.length) * 100)
                    : 0;
                return (
                  <button
                    aria-pressed={selectedId === run.id}
                    className={`execution-row ${selectedId === run.id ? "execution-row--selected" : ""}`}
                    key={run.id}
                    onClick={() => setSelectedId(run.id)}
                    type="button"
                  >
                    <span className="execution-row__top">
                      <span className="execution-row__number">
                        Run #{run.id}
                      </span>
                      <StatusPill status={run.status} />
                    </span>
                    <strong className="execution-row__objective">{run.objective}</strong>
                    <span className="execution-row__meta">
                      Task #{run.task_id} · {formatDate(run.created_at)}
                    </span>
                    <span className="progress-track">
                      <span style={{ width: `${progress}%` }} />
                    </span>
                    <span className="execution-row__progress">
                      {done} of {run.steps.length} steps completed
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          {selectedRun && (
            <ExecutionDetails
              actionBusy={actionId === selectedRun.id}
              onCancel={() => confirmCancel(selectedRun)}
              onRecover={() => confirmRecovery(selectedRun)}
              onRetryStep={(stepId) => confirmRetryStep(selectedRun, stepId)}
              run={selectedRun}
            />
          )}
        </div>
      )}

      {launchOpen && (
        <LaunchRunModal
          onClose={() => setLaunchOpen(false)}
          onStarted={(run) => {
            setLaunchOpen(false);
            setSelectedId(run.id);
            notify(`Execution #${run.id} queued.`);
            void refresh();
          }}
          onError={(message) => notify(message, "error")}
        />
      )}
    </div>
  );
}

function ExecutionDetails({
  run,
  actionBusy,
  onCancel,
  onRecover,
  onRetryStep,
}: {
  run: ExecutionRun;
  actionBusy: boolean;
  onCancel: () => void;
  onRecover: () => void;
  onRetryStep: (stepId: number) => void;
}) {
  const completed = run.steps.filter((step) => step.status === "completed").length;
  const canCancel = ["pending", "running"].includes(run.status);
  const canRecover = ["pending", "running"].includes(run.status);

  return (
    <section className="surface-card execution-details">
      <div className="execution-details__heading">
        <div>
          <p className="eyebrow">Execution #{run.id} · Task #{run.task_id}</p>
          <h2>{run.objective}</h2>
        </div>
        <StatusPill status={run.status} />
      </div>
      {run.expected_outcome && (
        <p className="execution-details__expectation">{run.expected_outcome}</p>
      )}
      <div className="execution-meta-grid">
        <div>
          <span>Steps</span>
          <strong>{completed} / {run.steps.length}</strong>
        </div>
        <div>
          <span>Started</span>
          <strong>{formatDate(run.started_at)}</strong>
        </div>
        <div>
          <span>Heartbeat</span>
          <strong>{formatDate(run.heartbeat_at)}</strong>
        </div>
        <div>
          <span>Lease expires</span>
          <strong>{formatDate(run.lease_expires_at)}</strong>
        </div>
      </div>
      <div className="execution-details__actions">
        {canRecover && (
          <Button
            disabled={actionBusy}
            icon={<RotateCcw size={15} />}
            onClick={onRecover}
          >
            Recover
          </Button>
        )}
        {canCancel && (
          <Button
            disabled={actionBusy}
            icon={<X size={15} />}
            onClick={onCancel}
            variant="danger"
          >
            Cancel run
          </Button>
        )}
      </div>

      <div className="section-heading execution-step-heading">
        <div>
          <h3>Execution steps</h3>
          <p>Inputs, dependencies, outcomes, and retry state</p>
        </div>
      </div>
      <ol className="step-list">
        {run.steps
          .slice()
          .sort((left, right) => left.step_number - right.step_number)
          .map((step) => (
            <li className="step-card" key={step.id}>
              <div className="step-card__rail">
                <span className={`step-number step-number--${step.status}`}>
                  {step.status === "completed" ? (
                    <CheckCircle2 size={16} />
                  ) : (
                    step.step_number
                  )}
                </span>
                {step.step_number !== run.steps.length && (
                  <span className="step-connector" />
                )}
              </div>
              <div className="step-card__content">
                <div className="step-card__top">
                  <div>
                    <p className="eyebrow">
                      Step {step.step_number}
                      {step.runtime_operation
                        ? ` · ${step.runtime_operation.replaceAll("_", " ")}`
                        : ""}
                    </p>
                    <h4>{step.description}</h4>
                  </div>
                  <StatusPill status={step.status} />
                </div>
                <div className="step-facts">
                  <span>Agent #{step.agent_id}</span>
                  <span>{step.attempt_count} attempts</span>
                  {step.duration_ms !== null && <span>{step.duration_ms} ms</span>}
                  {step.dependencies.length > 0 && (
                    <span>
                      <ArrowDown size={13} /> Depends on{" "}
                      {step.dependencies.map((number) => `Step ${number}`).join(", ")}
                    </span>
                  )}
                </div>
                {step.outcome_unknown && (
                  <div className="notice notice--warning">
                    <AlertTriangle size={16} />
                    External outcome is unknown; the backend will not blindly replay it.
                  </div>
                )}
                {step.error_details && (
                  <div className="step-error">
                    <AlertTriangle size={15} />
                    <span>{step.error_details}</span>
                  </div>
                )}
                {step.output !== null && step.output !== undefined && (
                  <details className="step-output">
                    <summary>
                      <CheckCircle2 size={15} /> View persisted output
                      <ArrowRight size={14} />
                    </summary>
                    <pre>{JSON.stringify(step.output, null, 2)}</pre>
                  </details>
                )}
                {step.status === "failed" && (
                  <div className="step-card__retry">
                    <Button
                      disabled={actionBusy}
                      icon={<RotateCcw size={14} />}
                      onClick={() => onRetryStep(step.id)}
                      variant="secondary"
                    >
                      Retry failed step
                    </Button>
                  </div>
                )}
              </div>
            </li>
          ))}
      </ol>
      {run.steps.length === 0 && (
        <EmptyState
          description="The run is persisted but currently has no step records."
          icon={<Clock3 size={20} />}
          title="No steps available"
        />
      )}
    </section>
  );
}

function LaunchRunModal({
  onClose,
  onStarted,
  onError,
}: {
  onClose: () => void;
  onStarted: (run: ExecutionRun) => void;
  onError: (message: string) => void;
}) {
  const [objective, setObjective] = useState("");
  const [contextText, setContextText] = useState("{}");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    let inputContext: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(contextText);
      if (
        !parsed ||
        typeof parsed !== "object" ||
        Array.isArray(parsed)
      ) {
        throw new Error("Input context must be a JSON object.");
      }
      if (!isJsonObject(parsed)) {
        throw new Error("Input context must be a JSON object.");
      }
      inputContext = parsed;
    } catch (parseError) {
      setError(readableError(parseError));
      return;
    }
    if (!objective.trim()) {
      setError("Enter an objective for the planner.");
      return;
    }

    setBusy(true);
    setError(null);
    try {
      const run = await api.startPlannedExecution({
        objective: objective.trim(),
        input_context: inputContext,
      });
      onStarted(run);
    } catch (requestError) {
      const message = readableError(requestError);
      setError(message);
      onError(message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      description="The planner creates and allocates a supported plan, then queues a durable execution through the existing API."
      onClose={onClose}
      size="large"
      title="Launch a planned execution"
    >
      {error && <ErrorPanel message={error} />}
      <form className="form-stack" onSubmit={(event) => void submit(event)}>
        <label className="field">
          <span>Objective</span>
          <textarea
            maxLength={5000}
            onChange={(event) => setObjective(event.target.value)}
            placeholder="Describe the outcome you want the agents to produce."
            required
            rows={3}
            value={objective}
          />
        </label>
        <label className="field">
          <span>Input context (JSON object)</span>
          <textarea
            className="code-input"
            onChange={(event) => setContextText(event.target.value)}
            spellCheck={false}
            value={contextText}
            rows={7}
          />
          <small>
            Provide only data required for the objective, such as a
            <code> csv_data</code> string for analysis.
          </small>
        </label>
        <div className="notice notice--info">
          <Workflow size={16} />
          Supported highest-selling-product CSV workflows use the local
          planner. Other objectives need a configured LLM provider and
          eligible agents. Created runs stay pending until a worker claims
          them.
        </div>
        <div className="button-row button-row--end">
          <Button disabled={busy} onClick={onClose} type="button">
            Close
          </Button>
          <Button disabled={busy} icon={<Play size={15} />} type="submit" variant="primary">
            {busy ? "Planning…" : "Plan and queue"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function isJsonObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
