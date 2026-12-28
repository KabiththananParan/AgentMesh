import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  CalendarDays,
  Check,
  CirclePlus,
  ListTodo,
  Pencil,
  RefreshCw,
  Trash2,
  UserPlus,
  UserRoundX,
  X,
} from "lucide-react";

import { api, readableError } from "@/api/client";
import type {
  Agent,
  AssignmentWrite,
  Task,
  TaskWrite,
} from "@/api/types";
import {
  AGENT_CAPABILITIES,
  AGENT_PERMISSIONS,
} from "@/api/vocabulary";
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

export function TasksView({
  notify,
  askConfirmation,
}: {
  notify: Notify;
  askConfirmation: AskConfirmation;
}) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Task | null>(null);
  const [saving, setSaving] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [nextTasks, nextAgents] = await Promise.all([
        api.listTasks(),
        api.listAgents(),
      ]);
      setTasks(nextTasks);
      setAgents(nextAgents);
      setSelectedId((current) =>
        current && nextTasks.some((task) => task.id === current)
          ? current
          : (nextTasks[0]?.id ?? null),
      );
    } catch (requestError) {
      setError(readableError(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // The request updates view state only after its API calls settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  const selectedTask = useMemo(
    () => tasks.find((task) => task.id === selectedId) ?? null,
    [selectedId, tasks],
  );
  const activeAgents = useMemo(
    () => agents.filter((agent) => agent.status === "active"),
    [agents],
  );

  function refreshFromUser() {
    setLoading(true);
    setError(null);
    void refresh();
  }

  async function saveTask(payload: TaskWrite) {
    if (saving) return;
    setSaving(true);
    try {
      if (editing) {
        await api.updateTask(editing.id, payload);
        notify("Task updated.");
      } else {
        const created = await api.createTask(payload);
        setSelectedId(created.id);
        notify("Task created.");
      }
      setEditorOpen(false);
      await refresh();
    } catch (requestError) {
      notify(readableError(requestError), "error");
    } finally {
      setSaving(false);
    }
  }

  function confirmCancel(task: Task) {
    askConfirmation({
      title: `Cancel task #${task.id}?`,
      description:
        "The backend will cancel this task and its active assignments. This cannot be undone.",
      confirmLabel: "Cancel task",
      danger: true,
      onConfirm: async () => {
        try {
          await api.cancelTask(task.id);
          notify("Task cancelled.");
          await refresh();
        } catch (requestError) {
          notify(readableError(requestError), "error");
        }
      },
    });
  }

  function confirmDelete(task: Task) {
    askConfirmation({
      title: `Delete “${task.title}”?`,
      description:
        "This permanently removes the task record through the backend. Related execution history may also be removed.",
      confirmLabel: "Delete task",
      danger: true,
      onConfirm: async () => {
        try {
          await api.deleteTask(task.id);
          setSelectedId(null);
          notify("Task deleted.");
          await refresh();
        } catch (requestError) {
          notify(readableError(requestError), "error");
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
              icon={<CirclePlus size={17} />}
              onClick={() => {
                setEditing(null);
                setEditorOpen(true);
              }}
              variant="primary"
            >
              Create task
            </Button>
          </div>
        }
        description="Create work, manage assignments, and follow task lifecycle changes."
        eyebrow="Work management"
        title="Tasks"
      />

      {error && <ErrorPanel message={error} onRetry={refreshFromUser} />}
      {loading && tasks.length === 0 ? (
        <LoadingPanel label="Loading your tasks…" />
      ) : tasks.length === 0 ? (
        <section className="surface-card">
          <EmptyState
            action={
              <Button
                icon={<CirclePlus size={16} />}
                onClick={() => setEditorOpen(true)}
                variant="primary"
              >
                Create a task
              </Button>
            }
            description="Tasks created here can be assigned to your agents. Use Executions to launch a planner-managed workflow."
            icon={<ListTodo size={23} />}
            title="No tasks yet"
          />
        </section>
      ) : (
        <div className="tasks-layout">
          <section aria-label="Task list" className="task-list surface-card">
            <div className="section-heading">
              <div>
                <h2>All tasks</h2>
                <p>{tasks.length} in your workspace</p>
              </div>
              <span className="count-chip">{tasks.length}</span>
            </div>
            <div className="task-list__items">
              {tasks.map((task) => (
                <button
                  aria-pressed={selectedId === task.id}
                  className={`task-row ${selectedId === task.id ? "task-row--selected" : ""}`}
                  key={task.id}
                  onClick={() => setSelectedId(task.id)}
                  type="button"
                >
                  <span className="task-row__icon">
                    <ListTodo size={17} />
                  </span>
                  <span className="task-row__main">
                    <strong>{task.title}</strong>
                    <span>
                      #{task.id} · {task.assignments.length}{" "}
                      {task.assignments.length === 1 ? "assignment" : "assignments"}
                    </span>
                  </span>
                  <StatusPill status={task.status} />
                </button>
              ))}
            </div>
          </section>

          {selectedTask && (
            <TaskDetails
              activeAgents={activeAgents}
              agents={agents}
              task={selectedTask}
              onAssign={async (payload) => {
                await api.assignAgent(selectedTask.id, payload);
                notify("Agent assigned.");
                await refresh();
              }}
              onAutoAssign={async (payload) => {
                await api.automaticallyAssignAgent(selectedTask.id, payload);
                notify("Best eligible agent assigned.");
                await refresh();
              }}
              onCancelAssignment={async (assignmentId) => {
                await api.cancelAssignment(selectedTask.id, assignmentId);
                notify("Assignment cancelled.");
                await refresh();
              }}
              onCancelTask={() => confirmCancel(selectedTask)}
              onDelete={() => confirmDelete(selectedTask)}
              onEdit={() => {
                setEditing(selectedTask);
                setEditorOpen(true);
              }}
            />
          )}
        </div>
      )}

      {editorOpen && (
        <TaskEditor
          busy={saving}
          task={editing}
          onClose={() => setEditorOpen(false)}
          onSave={(payload) => void saveTask(payload)}
        />
      )}
    </div>
  );
}

function TaskDetails({
  task,
  agents,
  activeAgents,
  onEdit,
  onCancelTask,
  onDelete,
  onAssign,
  onAutoAssign,
  onCancelAssignment,
}: {
  task: Task;
  agents: Agent[];
  activeAgents: Agent[];
  onEdit: () => void;
  onCancelTask: () => void;
  onDelete: () => void;
  onAssign: (payload: AssignmentWrite) => Promise<void>;
  onAutoAssign: (payload: {
    role: string;
    required_capabilities: string[];
    required_permissions: string[];
  }) => Promise<void>;
  onCancelAssignment: (assignmentId: number) => Promise<void>;
}) {
  const [mode, setMode] = useState<"manual" | "automatic">("manual");
  const [agentId, setAgentId] = useState(String(activeAgents[0]?.id ?? ""));
  const [role, setRole] = useState("Execution agent");
  const [requiredCapabilities, setRequiredCapabilities] = useState<string[]>([]);
  const [requiredPermissions, setRequiredPermissions] = useState<string[]>([]);
  const [requiredAutoCapabilities, setRequiredAutoCapabilities] = useState<string[]>([]);
  const [requiredAutoPermissions, setRequiredAutoPermissions] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [assignmentBusyId, setAssignmentBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const selectedAgent = activeAgents.find((agent) => agent.id === Number(agentId));

  function toggle(
    value: string,
    values: string[],
    setValues: (next: string[]) => void,
  ) {
    setValues(
      values.includes(value)
        ? values.filter((item) => item !== value)
        : [...values, value],
    );
  }

  async function submitAssignment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === "manual") {
        if (!selectedAgent) throw new Error("Choose an active agent.");
        await onAssign({
          agent_id: selectedAgent.id,
          role: role.trim(),
          required_capabilities: requiredCapabilities,
          required_permissions: requiredPermissions,
        });
      } else {
        await onAutoAssign({
          role: role.trim(),
          required_capabilities: requiredAutoCapabilities,
          required_permissions: requiredAutoPermissions,
        });
      }
      setRequiredCapabilities([]);
      setRequiredPermissions([]);
      setRequiredAutoCapabilities([]);
      setRequiredAutoPermissions([]);
    } catch (requestError) {
      setError(readableError(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function cancelAssignment(assignmentId: number) {
    if (assignmentBusyId !== null) return;
    setAssignmentBusyId(assignmentId);
    setError(null);
    try {
      await onCancelAssignment(assignmentId);
    } catch (requestError) {
      setError(readableError(requestError));
    } finally {
      setAssignmentBusyId(null);
    }
  }

  return (
    <section className="surface-card task-details">
      <div className="task-details__title">
        <div>
          <p className="eyebrow">Task #{task.id}</p>
          <h2>{task.title}</h2>
        </div>
        <StatusPill status={task.status} />
      </div>
      <p className="task-details__description">{task.description}</p>
      <div className="task-meta">
        <span>
          <CalendarDays size={15} /> Created {formatDate(task.created_at)}
        </span>
        {task.completed_at && (
          <span>
            <Check size={15} /> Completed {formatDate(task.completed_at)}
          </span>
        )}
      </div>

      <div className="section-heading task-section-heading">
        <div>
          <h3>Assignments</h3>
          <p>Assignments are validated and synchronized by the API.</p>
        </div>
        <span className="count-chip">{task.assignments.length}</span>
      </div>
      {task.assignments.length === 0 ? (
        <div className="assignment-empty">
          <UserPlus size={18} />
          <span>No agents assigned yet.</span>
        </div>
      ) : (
        <ul className="assignment-list">
          {task.assignments.map((assignment) => {
            const agent = agents.find((item) => item.id === assignment.agent_id);
            return (
              <li className="assignment-row" key={assignment.id}>
                <span className="assignment-row__avatar">
                  <UserPlus size={15} />
                </span>
                <div className="assignment-row__copy">
                  <strong>{agent?.name ?? `Agent #${assignment.agent_id}`}</strong>
                  <span>{assignment.role}</span>
                </div>
                <StatusPill status={assignment.status} />
                {!["completed", "failed", "cancelled", "rejected"].includes(
                  assignment.status,
                ) && (
                  <button
                    aria-label={`Cancel assignment ${assignment.id}`}
                    className="icon-button icon-button--danger"
                    disabled={assignmentBusyId === assignment.id}
                    onClick={() => void cancelAssignment(assignment.id)}
                    type="button"
                  >
                    <UserRoundX size={15} />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {!["completed", "failed", "cancelled"].includes(task.status) && (
        <div className="assignment-box">
          <div className="assignment-box__header">
            <h3>Add an agent</h3>
            <div aria-label="Assignment mode" className="segmented-control">
              <button
                aria-pressed={mode === "manual"}
                className={mode === "manual" ? "is-selected" : ""}
                onClick={() => setMode("manual")}
                type="button"
              >
                Choose agent
              </button>
              <button
                aria-pressed={mode === "automatic"}
                className={mode === "automatic" ? "is-selected" : ""}
                onClick={() => setMode("automatic")}
                type="button"
              >
                Auto-assign
              </button>
            </div>
          </div>
          {error && <ErrorPanel message={error} />}
          <form className="form-stack form-stack--compact" onSubmit={(event) => void submitAssignment(event)}>
            <div className="form-grid">
              {mode === "manual" ? (
                <label className="field">
                  <span>Active agent</span>
                  <select
                    onChange={(event) => {
                      setAgentId(event.target.value);
                      setRequiredCapabilities([]);
                      setRequiredPermissions([]);
                    }}
                    required
                    value={agentId}
                  >
                    <option value="">Select an agent</option>
                    {activeAgents.map((agent) => (
                      <option key={agent.id} value={agent.id}>
                        {agent.name}
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <div className="assignment-auto-note">
                  <UserPlus size={16} />
                  <span>
                    The backend selects the highest-ranked active agent that
                    satisfies the chosen requirements.
                  </span>
                </div>
              )}
              <label className="field">
                <span>Assignment role</span>
                <input
                  maxLength={100}
                  onChange={(event) => setRole(event.target.value)}
                  required
                  value={role}
                />
              </label>
            </div>

            {mode === "manual" && selectedAgent && (
              <RequirementPicker
                capabilities={selectedAgent.capabilities.map((item) => item.capability)}
                permissions={selectedAgent.permissions.map((item) => item.permission)}
                requiredCapabilities={requiredCapabilities}
                requiredPermissions={requiredPermissions}
                setRequiredCapabilities={setRequiredCapabilities}
                setRequiredPermissions={setRequiredPermissions}
                toggle={toggle}
              />
            )}
            {mode === "automatic" && (
              <RequirementPicker
                capabilities={[...AGENT_CAPABILITIES]}
                permissions={[...AGENT_PERMISSIONS]}
                requiredCapabilities={requiredAutoCapabilities}
                requiredPermissions={requiredAutoPermissions}
                setRequiredCapabilities={setRequiredAutoCapabilities}
                setRequiredPermissions={setRequiredAutoPermissions}
                toggle={toggle}
              />
            )}
            <div className="button-row button-row--end">
              <Button
                disabled={
                  busy ||
                  (mode === "manual" && activeAgents.length === 0) ||
                  !role.trim()
                }
                icon={<UserPlus size={15} />}
                type="submit"
                variant="primary"
              >
                {busy ? "Assigning…" : mode === "manual" ? "Assign agent" : "Find and assign"}
              </Button>
            </div>
          </form>
        </div>
      )}

      <div className="button-row task-details__actions">
        {!["completed", "failed", "cancelled"].includes(task.status) && (
          <Button icon={<Pencil size={15} />} onClick={onEdit}>
            Edit task
          </Button>
        )}
        {!["completed", "failed", "cancelled"].includes(task.status) && (
          <Button
            icon={<X size={15} />}
            onClick={onCancelTask}
            variant="danger"
          >
            Cancel task
          </Button>
        )}
        <Button
          icon={<Trash2 size={15} />}
          onClick={onDelete}
          variant="ghost"
        >
          Delete
        </Button>
      </div>
    </section>
  );
}

function RequirementPicker({
  capabilities,
  permissions,
  requiredCapabilities,
  requiredPermissions,
  setRequiredCapabilities,
  setRequiredPermissions,
  toggle,
}: {
  capabilities: string[];
  permissions: string[];
  requiredCapabilities: string[];
  requiredPermissions: string[];
  setRequiredCapabilities: (next: string[]) => void;
  setRequiredPermissions: (next: string[]) => void;
  toggle: (
    value: string,
    current: string[],
    setCurrent: (next: string[]) => void,
  ) => void;
}) {
  return (
    <div className="requirement-picker">
      <fieldset className="choice-fieldset choice-fieldset--small">
        <legend>Required capabilities</legend>
        <div className="choice-grid choice-grid--compact">
          {capabilities.map((capability) => (
            <label className="choice-item" key={capability}>
              <input
                checked={requiredCapabilities.includes(capability)}
                onChange={() =>
                  toggle(capability, requiredCapabilities, setRequiredCapabilities)
                }
                type="checkbox"
              />
              <span>{capability.replaceAll("_", " ")}</span>
            </label>
          ))}
          {capabilities.length === 0 && (
            <span className="muted-copy">No capabilities available</span>
          )}
        </div>
      </fieldset>
      <fieldset className="choice-fieldset choice-fieldset--small">
        <legend>Required permissions</legend>
        <div className="choice-grid choice-grid--compact">
          {permissions.map((permission) => (
            <label className="choice-item" key={permission}>
              <input
                checked={requiredPermissions.includes(permission)}
                onChange={() =>
                  toggle(permission, requiredPermissions, setRequiredPermissions)
                }
                type="checkbox"
              />
              <span>{permission.replaceAll("_", " ")}</span>
            </label>
          ))}
          {permissions.length === 0 && (
            <span className="muted-copy">No permissions available</span>
          )}
        </div>
      </fieldset>
    </div>
  );
}

function TaskEditor({
  task,
  busy,
  onClose,
  onSave,
}: {
  task: Task | null;
  busy: boolean;
  onClose: () => void;
  onSave: (payload: TaskWrite) => void;
}) {
  const [title, setTitle] = useState(task?.title ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (!title.trim() || !description.trim()) {
      setError("Enter both a task title and description.");
      return;
    }
    setError(null);
    onSave({ title: title.trim(), description: description.trim() });
  }

  return (
    <Modal
      description="Task content is saved to your account and remains subject to backend ownership checks."
      onClose={onClose}
      title={task ? "Edit task" : "Create a task"}
    >
      {error && <ErrorPanel message={error} />}
      <form className="form-stack" onSubmit={submit}>
        <label className="field">
          <span>Title</span>
          <input
            maxLength={255}
            onChange={(event) => setTitle(event.target.value)}
            required
            value={title}
          />
        </label>
        <label className="field">
          <span>Description</span>
          <textarea
            onChange={(event) => setDescription(event.target.value)}
            required
            rows={5}
            value={description}
          />
        </label>
        <div className="button-row button-row--end">
          <Button disabled={busy} onClick={onClose} type="button">
            Close
          </Button>
          <Button disabled={busy} icon={<Check size={16} />} type="submit" variant="primary">
            {busy ? "Saving…" : task ? "Save task" : "Create task"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
