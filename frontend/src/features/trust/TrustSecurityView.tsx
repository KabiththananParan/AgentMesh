import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Fingerprint,
  RefreshCw,
  Shield,
  ShieldAlert,
  ShieldCheck,
  UserRoundCheck,
} from "lucide-react";

import { api, readableError } from "@/api/client";
import type {
  Agent,
  AgentOutcome,
  AgentReputation,
  SecurityEvent,
} from "@/api/types";
import {
  EmptyState,
  ErrorPanel,
  LoadingPanel,
  PageHeader,
  StatusPill,
} from "@/components/ui";
import { formatDate, formatScore, titleCase } from "@/lib/format";

export function TrustSecurityView() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [reputation, setReputation] = useState<AgentReputation | null>(null);
  const [outcomes, setOutcomes] = useState<AgentOutcome[]>([]);
  const [events, setEvents] = useState<SecurityEvent[]>([]);
  const [loadingAgents, setLoadingAgents] = useState(true);
  const [loadedDetailsFor, setLoadedDetailsFor] = useState<number | null>(null);
  const [loadingEvents, setLoadingEvents] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [eventError, setEventError] = useState<string | null>(null);

  const selectedAgent = useMemo(
    () => agents.find((agent) => agent.id === selectedId) ?? null,
    [agents, selectedId],
  );

  const loadAgents = useCallback(async () => {
    try {
      const currentAgents = await api.listAgents();
      setAgents(currentAgents);
      setError(null);
      setSelectedId((current) =>
        current && currentAgents.some((agent) => agent.id === current)
          ? current
          : (currentAgents[0]?.id ?? null),
      );
    } catch (requestError) {
      setError(readableError(requestError));
    } finally {
      setLoadingAgents(false);
    }
  }, []);

  const loadEvents = useCallback(async () => {
    try {
      setEvents(await api.listSecurityEvents());
    } catch (requestError) {
      setEventError(readableError(requestError));
    } finally {
      setLoadingEvents(false);
    }
  }, []);

  useEffect(() => {
    // These requests update view state only after their API calls settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadAgents();
    void loadEvents();
  }, [loadAgents, loadEvents]);

  useEffect(() => {
    if (selectedId === null) return;
    let active = true;
    Promise.all([
      api.getAgentReputation(selectedId),
      api.listAgentOutcomes(selectedId),
    ])
      .then(([nextReputation, nextOutcomes]) => {
        if (!active) return;
        setReputation(nextReputation);
        setOutcomes(nextOutcomes);
        setError(null);
      })
      .catch((requestError: unknown) => {
        if (active) {
          setReputation(null);
          setOutcomes([]);
          setError(readableError(requestError));
        }
      })
      .finally(() => {
        if (active) setLoadedDetailsFor(selectedId);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const loadingDetails =
    selectedId !== null && loadedDetailsFor !== selectedId;
  const successful = reputation?.successful_tasks ?? 0;
  const failed = reputation?.failed_tasks ?? 0;
  const latestOutcome = outcomes[0];
  const refreshTrustData = useCallback(() => {
    setLoadingAgents(true);
    setLoadingEvents(true);
    setError(null);
    setEventError(null);
    void loadAgents();
    void loadEvents();
  }, [loadAgents, loadEvents]);

  return (
    <div className="view-stack">
      <PageHeader
        action={
          <button
            className="button button--secondary"
            disabled={loadingAgents || loadingEvents}
            onClick={refreshTrustData}
            type="button"
          >
            <RefreshCw
              className={loadingAgents || loadingEvents ? "spin" : ""}
              size={15}
            />
            Refresh trust data
          </button>
        }
        description="Inspect execution-derived reputation and security events visible to your account."
        eyebrow="Trust center"
        title="Trust & security"
      />

      {error && <ErrorPanel message={error} />}

      <div className="trust-page-grid">
        <section className="surface-card trust-agent-selector">
          <div className="section-heading">
            <div>
              <h2>Agent reputation</h2>
              <p>Trust is based on persisted execution outcomes.</p>
            </div>
            <ShieldCheck className="section-icon" size={18} />
          </div>
          {loadingAgents && agents.length === 0 ? (
            <LoadingPanel label="Loading agents…" />
          ) : agents.length === 0 ? (
            <EmptyState
              description="Register an agent to see identity and trust information."
              icon={<Shield size={22} />}
              title="No agents available"
            />
          ) : (
            <label className="field">
              <span>Select agent</span>
              <select
                onChange={(event) => {
                  setLoadedDetailsFor(null);
                  setSelectedId(Number(event.target.value));
                }}
                value={selectedId ?? ""}
              >
                {agents.map((agent) => (
                  <option key={agent.id} value={agent.id}>
                    {agent.name} · #{agent.id}
                  </option>
                ))}
              </select>
            </label>
          )}

          {selectedAgent && (
            <>
              {loadingDetails ? (
                <LoadingPanel label="Loading reputation history…" />
              ) : reputation ? (
                <div className="reputation-summary">
                  <div className="reputation-score">
                    <span>Trust score</span>
                    <strong>{formatScore(reputation.trust_score)}</strong>
                    <span>{reputation.score_formula}</span>
                  </div>
                  <div className="reputation-counts">
                    <div>
                      <strong>{reputation.successful_tasks}</strong>
                      <span>Successful</span>
                    </div>
                    <div>
                      <strong>{reputation.failed_tasks}</strong>
                      <span>Failed</span>
                    </div>
                    <div>
                      <strong>{reputation.total_outcomes}</strong>
                      <span>Total outcomes</span>
                    </div>
                    <div>
                      <strong>{reputation.total_reviews}</strong>
                      <span>Reviews</span>
                    </div>
                  </div>
                </div>
              ) : (
                <p className="muted-copy">
                  No reputation summary is available for this agent.
                </p>
              )}
            </>
          )}
        </section>

        {selectedAgent && (
          <section className="surface-card identity-overview">
            <div className="section-heading">
              <div>
                <h2>Agent identity</h2>
                <p>{selectedAgent.name}</p>
              </div>
              {selectedAgent.identity_verified ? (
                <span className="verified-label">
                  <UserRoundCheck size={15} /> Verified
                </span>
              ) : (
                <span className="unverified-label">Owner-bound</span>
              )}
            </div>
            {selectedAgent.identity_verified ? (
              <>
                <div className="fingerprint-value">
                  <Fingerprint size={16} />
                  <code>{selectedAgent.identity_fingerprint}</code>
                </div>
                <p className="muted-copy">
                  Verified {formatDate(selectedAgent.identity_verified_at)}.
                  The key is immutable through the current API.
                </p>
              </>
            ) : (
              <p className="muted-copy">
                This agent has no registered Ed25519 key. Legacy owner-bound
                identities remain supported by the backend.
              </p>
            )}
          </section>
        )}

        <section className="surface-card outcome-history">
          <div className="section-heading">
            <div>
              <h2>Outcome history</h2>
              <p>
                {selectedAgent
                  ? `Latest persisted outcomes for ${selectedAgent.name}`
                  : "Select an agent to view task outcomes"}
              </p>
            </div>
            <Activity className="section-icon" size={18} />
          </div>
          {loadingDetails ? (
            <LoadingPanel label="Loading outcomes…" />
          ) : outcomes.length === 0 ? (
            <EmptyState
              description="Only terminal, verifiable execution results are included. Unknown external outcomes are excluded."
              icon={<ShieldCheck size={22} />}
              title="No verifiable outcomes yet"
            />
          ) : (
            <>
              <div className="outcome-totals">
                <span className="outcome-total outcome-total--success">
                  <ShieldCheck size={15} /> {successful} successful
                </span>
                <span className="outcome-total outcome-total--failed">
                  <ShieldAlert size={15} /> {failed} failed
                </span>
                {latestOutcome && (
                  <span className="outcome-latest">
                    Latest {formatDate(latestOutcome.created_at)}
                  </span>
                )}
              </div>
              <p className="muted-copy">
                Counts use the full reputation summary; the table below shows
                the latest {outcomes.length} outcome records.
              </p>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Result</th>
                      <th>Execution</th>
                      <th>Assignment</th>
                      <th>Evidence digest</th>
                      <th>Recorded</th>
                    </tr>
                  </thead>
                  <tbody>
                    {outcomes.map((outcome) => (
                      <tr key={outcome.id}>
                        <td>
                          <StatusPill
                            status={outcome.succeeded ? "completed" : "failed"}
                          />
                        </td>
                        <td>#{outcome.execution_id}</td>
                        <td>#{outcome.task_assignment_id}</td>
                        <td>
                          <code className="digest-value">
                            {outcome.evidence_digest}
                          </code>
                        </td>
                        <td>{formatDate(outcome.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>

        <section className="surface-card security-events">
          <div className="section-heading">
            <div>
              <h2>Security events</h2>
              <p>Events authorized for your account by the backend</p>
            </div>
            <ShieldAlert className="section-icon" size={18} />
          </div>
          {eventError && <ErrorPanel message={eventError} />}
          {loadingEvents ? (
            <LoadingPanel label="Loading security events…" />
          ) : events.length === 0 ? (
            <EmptyState
              description="Identity denials, capability mismatches, and other recorded events will appear here."
              icon={<Shield size={22} />}
              title="No security events"
            />
          ) : (
            <ul className="security-event-list">
              {events.map((event) => (
                <li className="security-event" key={event.id}>
                  <span
                    className={`security-event__icon ${event.severity === "warning" || event.severity === "error" ? "security-event__icon--warning" : ""}`}
                  >
                    {event.severity === "warning" || event.severity === "error" ? (
                      <ShieldAlert size={16} />
                    ) : (
                      <ShieldCheck size={16} />
                    )}
                  </span>
                  <div className="security-event__main">
                    <div className="security-event__title">
                      <strong>{titleCase(event.event_type)}</strong>
                      <StatusPill status={event.severity} />
                    </div>
                    <span>
                      {event.agent_id !== null
                        ? `Agent #${event.agent_id}`
                        : "User event"}
                      {event.actor_user_id !== null
                        ? ` · Actor #${event.actor_user_id}`
                        : ""}
                      {" · "}
                      {formatDate(event.created_at)}
                    </span>
                    <details className="event-details">
                      <summary>Event details</summary>
                      <pre>{JSON.stringify(event.details, null, 2)}</pre>
                    </details>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
