export type UserRole = "admin" | "agent_owner" | "user";
export type AgentStatus = "active" | "inactive" | "suspended" | "deleted";
export type TaskStatus =
  | "pending"
  | "planning"
  | "in_progress"
  | "completed"
  | "failed"
  | "cancelled";
export type AssignmentStatus =
  | "assigned"
  | "accepted"
  | "in_progress"
  | "completed"
  | "rejected"
  | "failed"
  | "cancelled";
export type ExecutionStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "cancelled";
export type ExecutionStepStatus = ExecutionStatus;

export interface UserProfile {
  id: number;
  username: string;
  email: string;
  role: UserRole;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface AgentCapability {
  capability: string;
}

export interface AgentPermission {
  permission: string;
}

export interface Agent {
  id: number;
  owner_id: number;
  name: string;
  description: string | null;
  capabilities: AgentCapability[];
  permissions: AgentPermission[];
  status: AgentStatus;
  created_at: string;
  identity_fingerprint: string | null;
  identity_verified_at: string | null;
  identity_verified: boolean;
}

export interface AgentWrite {
  name: string;
  description?: string | null;
  capabilities: string[];
  permissions: string[];
}

export interface TaskAssignment {
  id: number;
  agent_id: number;
  role: string;
  status: AssignmentStatus;
  assigned_at: string;
  completed_at: string | null;
}

export interface Task {
  id: number;
  user_id: number;
  title: string;
  description: string;
  status: TaskStatus;
  created_at: string;
  completed_at: string | null;
  assignments: TaskAssignment[];
}

export interface TaskWrite {
  title: string;
  description: string;
}

export interface ExecutionStep {
  id: number;
  execution_id: number;
  task_assignment_id: number;
  agent_id: number;
  step_number: number;
  description: string;
  runtime_operation: string | null;
  dependencies: number[];
  status: ExecutionStepStatus;
  input_context: Record<string, unknown>;
  output: unknown;
  error_details: string | null;
  attempt_count: number;
  duration_ms: number | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  lease_expires_at: string | null;
  outcome_unknown: boolean;
}

export interface ExecutionRun {
  id: number;
  task_id: number;
  status: ExecutionStatus;
  objective: string;
  expected_outcome: string | null;
  plan_snapshot: Record<string, unknown>;
  input_context: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  heartbeat_at: string | null;
  lease_expires_at: string | null;
  updated_at: string;
  steps: ExecutionStep[];
}

export interface AgentReputation {
  agent_id: number;
  score: string | number;
  total_reviews: number;
  successful_tasks: number;
  failed_tasks: number;
  total_outcomes: number;
  trust_score: string | number;
  identity_verified: boolean;
  score_formula: string;
}

export interface AgentOutcome {
  id: number;
  agent_id: number;
  execution_id: number;
  task_assignment_id: number;
  succeeded: boolean;
  evidence_digest: string;
  created_at: string;
}

export interface SecurityEvent {
  id: number;
  actor_user_id: number | null;
  agent_id: number | null;
  event_type: string;
  severity: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface PlannerRequest {
  objective: string;
  input_context: Record<string, unknown>;
}

export interface AssignmentWrite {
  agent_id: number;
  role: string;
  required_capabilities: string[];
  required_permissions: string[];
}

export interface AutomaticAssignmentWrite {
  role: string;
  required_capabilities: string[];
  required_permissions: string[];
}

export interface HealthResponse {
  status: string;
}
