import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  Bot,
  Fingerprint,
  Pencil,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserRoundCheck,
} from "lucide-react";

import { api, readableError } from "@/api/client";
import type { Agent, AgentReputation, AgentWrite } from "@/api/types";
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
import { formatDate, formatScore } from "@/lib/format";

const emptyForm: AgentWrite = {
  name: "",
  description: "",
  capabilities: [],
  permissions: [],
};

export function AgentsView({
  notify,
  askConfirmation,
}: {
  notify: Notify;
  askConfirmation: AskConfirmation;
}) {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [reputations, setReputations] = useState<Record<number, AgentReputation>>({});
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Agent | null>(null);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const currentAgents = await api.listAgents();
      setAgents(currentAgents);
      setError(null);
      setSelectedId((current) =>
        current && currentAgents.some((agent) => agent.id === current)
          ? current
          : (currentAgents[0]?.id ?? null),
      );
      const reputationResults = await Promise.allSettled(
        currentAgents.map((agent) => api.getAgentReputation(agent.id)),
      );
      const nextReputations: Record<number, AgentReputation> = {};
      let failedReputationCount = 0;
      let firstReputationError: string | null = null;
      reputationResults.forEach((result, index) => {
        if (result.status === "fulfilled") {
          nextReputations[currentAgents[index].id] = result.value;
        } else {
          failedReputationCount += 1;
          firstReputationError ??= readableError(result.reason);
        }
      });
      setReputations(nextReputations);
      if (failedReputationCount > 0) {
        setError(
          `Trust data could not be loaded for ${failedReputationCount} agent(s): ${firstReputationError}`,
        );
      }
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
  }, [refresh]);

  const selectedAgent = useMemo(
    () => agents.find((agent) => agent.id === selectedId) ?? null,
    [agents, selectedId],
  );

  function openCreate() {
    setEditing(null);
    setFormOpen(true);
  }

  function openEdit(agent: Agent) {
    setEditing(agent);
    setFormOpen(true);
  }

  async function saveAgent(payload: AgentWrite) {
    if (saving) return;
    setSaving(true);
    try {
      if (editing) {
        await api.updateAgent(editing.id, payload);
        notify("Agent profile updated.");
      } else {
        const created = await api.createAgent(payload);
        setSelectedId(created.id);
        notify("Agent registered.");
      }
      setFormOpen(false);
      await refresh();
    } catch (requestError) {
      notify(readableError(requestError), "error");
    } finally {
      setSaving(false);
    }
  }

  function requestDelete(agent: Agent) {
    askConfirmation({
      title: `Remove ${agent.name}?`,
      description:
        "This marks the agent as deleted. It will no longer appear in your active agent list or be eligible for new assignments.",
      confirmLabel: "Remove agent",
      danger: true,
      onConfirm: async () => {
        setDeletingId(agent.id);
        try {
          await api.deleteAgent(agent.id);
          setSelectedId((current) => (current === agent.id ? null : current));
          notify("Agent removed.");
          await refresh();
        } catch (requestError) {
          notify(readableError(requestError), "error");
        } finally {
          setDeletingId(null);
        }
      },
    });
  }

  function refreshFromUser() {
    setLoading(true);
    setError(null);
    void refresh();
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
              icon={<Plus size={17} />}
              onClick={openCreate}
              variant="primary"
            >
              Register agent
            </Button>
          </div>
        }
        description="Review capabilities, permissions, identity, and execution-derived trust."
        eyebrow="Your network"
        title="Agent management"
      />

      {error && <ErrorPanel message={error} onRetry={refreshFromUser} />}
      {loading && agents.length === 0 ? (
        <LoadingPanel label="Loading your agents…" />
      ) : agents.length === 0 ? (
        <section className="surface-card">
          <EmptyState
            action={
              <Button icon={<Plus size={16} />} onClick={openCreate} variant="primary">
                Register your first agent
              </Button>
            }
            description="Add an agent profile with the capabilities and permissions it is allowed to use."
            icon={<Bot size={23} />}
            title="No agents registered"
          />
        </section>
      ) : (
        <div className="agent-layout">
          <section aria-label="Agent list" className="agent-list">
            <div className="section-heading agent-list__heading">
              <div>
                <h2>Your agents</h2>
                <p>{agents.length} registered</p>
              </div>
              <span className="count-chip">{agents.length}</span>
            </div>
            {agents.map((agent) => (
              <article
                className={`agent-card ${selectedId === agent.id ? "agent-card--selected" : ""}`}
                key={agent.id}
              >
                <button
                  aria-pressed={selectedId === agent.id}
                  className="agent-card__select"
                  onClick={() => setSelectedId(agent.id)}
                  type="button"
                >
                  <span className="agent-avatar">
                    <Bot size={19} />
                  </span>
                  <span className="agent-card__copy">
                    <strong>{agent.name}</strong>
                    <span>{agent.description || "No description provided"}</span>
                  </span>
                </button>
                <div className="agent-card__meta">
                  <StatusPill status={agent.status} />
                  <span className="trust-inline">
                    <ShieldCheck size={14} />
                    {formatScore(reputations[agent.id]?.trust_score)}
                  </span>
                </div>
                <div className="agent-card__actions">
                  <button
                    aria-label={`Edit ${agent.name}`}
                    className="icon-button"
                    onClick={() => openEdit(agent)}
                    type="button"
                  >
                    <Pencil size={15} />
                  </button>
                  <button
                    aria-label={`Remove ${agent.name}`}
                    className="icon-button icon-button--danger"
                    disabled={deletingId === agent.id}
                    onClick={() => requestDelete(agent)}
                    type="button"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </article>
            ))}
          </section>

          {selectedAgent && (
            <AgentDetails
              agent={selectedAgent}
              reputation={reputations[selectedAgent.id]}
              onEdit={() => openEdit(selectedAgent)}
            />
          )}
        </div>
      )}

      {formOpen && (
        <AgentForm
          agent={editing}
          busy={saving}
          onClose={() => setFormOpen(false)}
          onSave={(payload) => void saveAgent(payload)}
        />
      )}
    </div>
  );
}

function AgentDetails({
  agent,
  reputation,
  onEdit,
}: {
  agent: Agent;
  reputation?: AgentReputation;
  onEdit: () => void;
}) {
  return (
    <section className="surface-card agent-details">
      <div className="agent-details__heading">
        <div className="agent-details__identity">
          <span className="agent-avatar agent-avatar--large">
            <Bot size={25} />
          </span>
          <div>
            <p className="eyebrow">Agent profile · #{agent.id}</p>
            <h2>{agent.name}</h2>
            <StatusPill status={agent.status} />
          </div>
        </div>
        <Button icon={<Pencil size={15} />} onClick={onEdit}>
          Edit profile
        </Button>
      </div>
      <p className="agent-details__description">
        {agent.description || "No description provided."}
      </p>

      <div className="trust-score-panel">
        <div className="trust-score-panel__icon">
          <ShieldCheck size={19} />
        </div>
        <div>
          <span>Execution-derived trust</span>
          <strong>{formatScore(reputation?.trust_score)}</strong>
        </div>
        <div className="trust-score-panel__stats">
          <span>{reputation?.successful_tasks ?? "—"} successful</span>
          <span>{reputation?.failed_tasks ?? "—"} failed</span>
        </div>
      </div>

      <div className="agent-details__grid">
        <div className="detail-block">
          <div className="detail-block__heading">
            <h3>Capabilities</h3>
            <span>{agent.capabilities.length}</span>
          </div>
          <div className="tag-list">
            {agent.capabilities.length > 0 ? (
              agent.capabilities.map(({ capability }) => (
                <span className="tag" key={capability}>
                  {capability.replaceAll("_", " ")}
                </span>
              ))
            ) : (
              <span className="muted-copy">No capabilities assigned</span>
            )}
          </div>
        </div>
        <div className="detail-block">
          <div className="detail-block__heading">
            <h3>Permissions</h3>
            <span>{agent.permissions.length}</span>
          </div>
          <div className="tag-list tag-list--permissions">
            {agent.permissions.length > 0 ? (
              agent.permissions.map(({ permission }) => (
                <span className="tag" key={permission}>
                  {permission.replaceAll("_", " ")}
                </span>
              ))
            ) : (
              <span className="muted-copy">No permissions assigned</span>
            )}
          </div>
        </div>
      </div>

      <div className="identity-card">
        <div className="detail-block__heading">
          <h3>Identity verification</h3>
          {agent.identity_verified ? (
            <span className="verified-label">
              <UserRoundCheck size={15} /> Verified
            </span>
          ) : (
            <span className="unverified-label">Owner-bound</span>
          )}
        </div>
        {agent.identity_verified ? (
          <>
            <div className="fingerprint-value">
              <Fingerprint size={16} />
              <code>{agent.identity_fingerprint}</code>
            </div>
            <p>Verified {formatDate(agent.identity_verified_at)}</p>
          </>
        ) : (
          <p>
            No cryptographic identity key is registered for this agent. Existing
            owner-bound agents remain eligible under backend policy.
          </p>
        )}
      </div>
      <div className="agent-details__footer">
        <span>Registered {formatDate(agent.created_at)}</span>
        <span>Owner ID {agent.owner_id}</span>
      </div>
    </section>
  );
}

function AgentForm({
  agent,
  busy,
  onClose,
  onSave,
}: {
  agent: Agent | null;
  busy: boolean;
  onClose: () => void;
  onSave: (payload: AgentWrite) => void;
}) {
  const [name, setName] = useState(agent?.name ?? emptyForm.name);
  const [description, setDescription] = useState(
    agent?.description ?? emptyForm.description ?? "",
  );
  const [capabilities, setCapabilities] = useState(
    agent?.capabilities.map((item) => item.capability) ?? [],
  );
  const [permissions, setPermissions] = useState(
    agent?.permissions.map((item) => item.permission) ?? [],
  );
  const [error, setError] = useState<string | null>(null);

  function toggle(
    value: string,
    current: string[],
    setCurrent: (next: string[]) => void,
  ) {
    setCurrent(
      current.includes(value)
        ? current.filter((entry) => entry !== value)
        : [...current, value],
    );
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const trimmedName = name.trim();
    if (trimmedName.length < 3) {
      setError("Agent name must contain at least 3 characters.");
      return;
    }
    setError(null);
    onSave({
      name: trimmedName,
      description: description.trim() || null,
      capabilities,
      permissions,
    });
  }

  return (
    <Modal
      description="Only declared capabilities and permissions are considered during allocation and execution."
      onClose={onClose}
      size="large"
      title={agent ? "Update agent profile" : "Register an agent"}
    >
      {error && <ErrorPanel message={error} />}
      <form className="form-stack" onSubmit={submit}>
        <div className="form-grid">
          <label className="field">
            <span>Agent name</span>
            <input
              maxLength={100}
              minLength={3}
              onChange={(event) => setName(event.target.value)}
              required
              value={name}
            />
          </label>
          <label className="field">
            <span>Description</span>
            <input
              maxLength={500}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What is this agent responsible for?"
              value={description}
            />
          </label>
        </div>
        <fieldset className="choice-fieldset">
          <legend>Capabilities</legend>
          <p>Choose only capabilities the agent can reliably perform.</p>
          <div className="choice-grid">
            {AGENT_CAPABILITIES.map((capability) => (
              <label className="choice-item" key={capability}>
                <input
                  checked={capabilities.includes(capability)}
                  onChange={() => toggle(capability, capabilities, setCapabilities)}
                  type="checkbox"
                />
                <span>{capability.replaceAll("_", " ")}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="choice-fieldset">
          <legend>Permissions</legend>
          <p>Permissions are validated independently from capabilities.</p>
          <div className="choice-grid choice-grid--compact">
            {AGENT_PERMISSIONS.map((permission) => (
              <label className="choice-item" key={permission}>
                <input
                  checked={permissions.includes(permission)}
                  onChange={() => toggle(permission, permissions, setPermissions)}
                  type="checkbox"
                />
                <span>{permission.replaceAll("_", " ")}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="button-row button-row--end">
          <Button disabled={busy} onClick={onClose} type="button">
            Cancel
          </Button>
          <Button disabled={busy} icon={<ShieldCheck size={16} />} type="submit" variant="primary">
            {busy ? "Saving…" : agent ? "Save changes" : "Register agent"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
