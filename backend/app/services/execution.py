import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import settings
from app.models.agent import Agent, AgentStatus
from app.models.execution import (
    ExecutionRun,
    ExecutionStatus,
    ExecutionStep,
    ExecutionStepStatus,
)
from app.models.task import Task, TaskStatus
from app.models.task_assignment import (
    AssignmentStatus,
    TaskAssignment,
)
from app.schemas.execution import (
    AgentExecutionRequest,
    AgentExecutionResult,
)
from app.schemas.planner_allocation import PlanAllocation
from app.services.agent_executor import (
    AgentExecutionError,
    AgentExecutor,
    build_agent_executor,
)
from app.services.assignment_lifecycle import (
    TERMINAL_TASK_STATUSES,
    cancel_task_as_owner_in_transaction,
    synchronize_task_status,
    update_assignment_as_agent_in_transaction,
)
from app.services.execution_context import (
    AgentExecutionContext,
    create_agent_execution_context,
)
from app.services.execution_lifecycle import (
    transition_execution,
    transition_execution_step,
)
from app.schemas.planner import effective_step_dependencies


logger = logging.getLogger(__name__)
DEPENDENCY_FAILURE = "A prerequisite step failed."


def _log_execution_event(
    level: int,
    event_type: str,
    message: str,
    **event_data: Any,
) -> None:
    logger.log(
        level,
        message,
        extra={
            "event_type": event_type,
            "event_data": event_data,
        },
    )


class ExecutionNotFoundError(LookupError):
    pass


class ExecutionConflictError(ValueError):
    pass


@dataclass(frozen=True)
class _DispatchOutcome:
    result: AgentExecutionResult | None
    error: AgentExecutionError | None
    attempts: int
    duration_ms: int


class ExecutionService:
    def __init__(
        self,
        db: Session,
        executor: AgentExecutor | None = None,
        max_parallel_steps: int | None = None,
        max_attempts: int | None = None,
    ):
        self.db = db
        self.executor = executor or build_agent_executor()
        self.max_parallel_steps = (
            settings.agent_execution_max_parallel_steps
            if max_parallel_steps is None
            else max_parallel_steps
        )
        self.max_attempts = (
            settings.agent_execution_max_attempts
            if max_attempts is None
            else max_attempts
        )
        if self.max_parallel_steps < 1:
            raise ValueError("max_parallel_steps must be at least one.")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one.")

    def create_execution(
        self,
        allocation: PlanAllocation,
        owner_id: int,
        task_id: int | None = None,
        input_context: dict[str, Any] | None = None,
    ) -> ExecutionRun:
        if not allocation.objective.strip():
            raise ExecutionConflictError("Execution objective is empty.")
        if not allocation.allocations:
            raise ExecutionConflictError(
                "The allocated plan does not contain any steps."
            )
        if allocation.unallocated_steps:
            raise ExecutionConflictError(
                "Every plan step must be allocated before execution."
            )

        try:
            task = self._get_or_create_task(
                allocation=allocation,
                owner_id=owner_id,
                task_id=task_id,
            )
            agent_by_id = self._load_and_validate_agents(
                allocation=allocation,
                owner_id=owner_id,
            )
            assignments = self._get_or_create_assignments(
                task=task,
                allocation=allocation,
            )

            run = ExecutionRun(
                task_id=task.id,
                owner_id=owner_id,
                objective=allocation.objective,
                expected_outcome=allocation.expected_outcome,
                plan_snapshot=allocation.model_dump(mode="json"),
                input_context=input_context or {},
            )
            self.db.add(run)
            self.db.flush()

            dependencies = effective_step_dependencies(
                [item.step for item in allocation.allocations]
            )

            for item in allocation.allocations:
                agent_id = item.agent_id
                if agent_id is None:
                    raise ExecutionConflictError(
                        "Every execution step must be allocated."
                    )
                agent = agent_by_id[agent_id]
                assignment = assignments[agent_id]
                self.db.add(
                    ExecutionStep(
                        execution_id=run.id,
                        task_assignment_id=assignment.id,
                        agent_id=agent.id,
                        step_number=item.step.step_number,
                        description=item.step.description,
                        runtime_operation=item.step.runtime_operation,
                        runtime_parameters=item.step.runtime_parameters,
                        dependencies=dependencies[item.step.step_number],
                        required_capabilities=(
                            item.step.required_capabilities
                        ),
                        required_permissions=(
                            item.step.required_permissions
                        ),
                        input_context={},
                        idempotency_key=(
                            f"agentmesh-{run.id}-{item.step.step_number}-"
                            f"{uuid4().hex}"
                        ),
                    )
                )

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_created",
            "Execution created",
            execution_id=run.id,
            task_id=task.id,
            owner_id=owner_id,
        )
        return self.get_execution(run.id, owner_id)

    def start_execution(
        self,
        allocation: PlanAllocation,
        owner_id: int,
        task_id: int | None = None,
        input_context: dict[str, Any] | None = None,
    ) -> ExecutionRun:
        run = self.create_execution(
            allocation=allocation,
            owner_id=owner_id,
            task_id=task_id,
            input_context=input_context,
        )
        self.run_execution(run.id, owner_id)
        return self.get_execution(run.id, owner_id)

    def run_next_pending_execution(self) -> bool:
        run = (
            self.db.query(ExecutionRun)
            .filter(ExecutionRun.status == ExecutionStatus.PENDING)
            .order_by(ExecutionRun.created_at, ExecutionRun.id)
            .with_for_update(skip_locked=True)
            .first()
        )
        if run is None:
            return False

        execution_id = run.id
        owner_id = run.owner_id
        try:
            self.run_execution(execution_id, owner_id)
        except (ExecutionConflictError, LookupError, PermissionError) as error:
            self._fail_pending_execution(
                execution_id,
                owner_id,
                str(error),
            )
        return True

    def _fail_pending_execution(
        self,
        execution_id: int,
        owner_id: int,
        message: str,
    ) -> None:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(
                ExecutionRun.id == execution_id,
                ExecutionRun.owner_id == owner_id,
            )
            .first()
        )
        if run_ref is None:
            return

        try:
            task = (
                self.db.query(Task)
                .filter(Task.id == run_ref.task_id)
                .with_for_update()
                .first()
            )
            run = (
                self.db.query(ExecutionRun)
                .filter(ExecutionRun.id == execution_id)
                .with_for_update()
                .first()
            )
            if (
                task is None
                or run is None
                or run.status != ExecutionStatus.PENDING
            ):
                return

            now = datetime.now(timezone.utc)
            steps = (
                self.db.query(ExecutionStep)
                .filter(ExecutionStep.execution_id == execution_id)
                .with_for_update()
                .all()
            )
            for step in steps:
                if step.status == ExecutionStepStatus.PENDING:
                    transition_execution_step(
                        step,
                        ExecutionStepStatus.FAILED,
                    )
                    step.error_details = message
                    step.completed_at = now

            transition_execution(run, ExecutionStatus.FAILED)
            run.completed_at = now
            task.status = TaskStatus.FAILED
            task.completed_at = now
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.ERROR,
            "execution_preflight_failed",
            "Execution failed before agent dispatch",
            execution_id=execution_id,
            owner_id=owner_id,
            error=message,
        )

    def run_execution(self, execution_id: int, owner_id: int) -> None:
        self._begin_execution(execution_id, owner_id)
        self._run_pending_steps(execution_id, owner_id)

    def get_execution(self, execution_id: int, owner_id: int) -> ExecutionRun:
        run = (
            self.db.query(ExecutionRun)
            .options(joinedload(ExecutionRun.steps))
            .filter(
                ExecutionRun.id == execution_id,
                ExecutionRun.owner_id == owner_id,
            )
            .first()
        )
        if run is None:
            raise ExecutionNotFoundError("Execution not found.")
        return run

    def list_executions(
        self,
        owner_id: int,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExecutionRun]:
        return (
            self.db.query(ExecutionRun)
            .options(joinedload(ExecutionRun.steps))
            .filter(ExecutionRun.owner_id == owner_id)
            .order_by(ExecutionRun.created_at.desc(), ExecutionRun.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

    def cancel_execution(
        self,
        execution_id: int,
        owner_id: int,
    ) -> ExecutionRun:
        run = (
            self.db.query(ExecutionRun)
            .filter(
                ExecutionRun.id == execution_id,
                ExecutionRun.owner_id == owner_id,
            )
            .first()
        )
        if run is None:
            raise ExecutionNotFoundError("Execution not found.")
        if run.status not in {
            ExecutionStatus.PENDING,
            ExecutionStatus.RUNNING,
        }:
            raise ExecutionConflictError(
                "Only pending or running executions can be cancelled."
            )

        try:
            cancel_task_as_owner_in_transaction(
                db=self.db,
                task_id=run.task_id,
                owner_id=owner_id,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_cancelled",
            "Execution cancelled",
            execution_id=execution_id,
            task_id=run.task_id,
            owner_id=owner_id,
        )
        return self.get_execution(execution_id, owner_id)

    def recover_execution(
        self,
        execution_id: int,
        owner_id: int,
    ) -> ExecutionRun:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(
                ExecutionRun.id == execution_id,
                ExecutionRun.owner_id == owner_id,
            )
            .first()
        )
        if run_ref is None:
            raise ExecutionNotFoundError("Execution not found.")

        try:
            task = (
                self.db.query(Task)
                .filter(Task.id == run_ref.task_id)
                .with_for_update()
                .first()
            )
            run = (
                self.db.query(ExecutionRun)
                .filter(ExecutionRun.id == execution_id)
                .with_for_update()
                .first()
            )
            if task is None or run is None:
                raise ExecutionNotFoundError("Execution not found.")
            if run.status != ExecutionStatus.RUNNING:
                raise ExecutionConflictError(
                    "Only running executions can be recovered."
                )

            active_steps = (
                self.db.query(ExecutionStep)
                .filter(
                    ExecutionStep.execution_id == execution_id,
                    ExecutionStep.status == ExecutionStepStatus.RUNNING,
                )
                .with_for_update()
                .all()
            )
            if active_steps:
                starts = [
                    step.started_at
                    for step in active_steps
                    if step.started_at is not None
                ]
                if not starts:
                    raise ExecutionConflictError(
                        "A running step is missing its start timestamp."
                    )
                starts = [
                    start.replace(tzinfo=timezone.utc)
                    if start.tzinfo is None
                    else start
                    for start in starts
                ]
                latest_start = max(starts)
                recovery_after = (
                    settings.agent_runtime_timeout_seconds
                    * self.max_attempts
                    + 2 * self.max_attempts
                    + 5
                )
                elapsed = (
                    datetime.now(timezone.utc) - latest_start
                ).total_seconds()
                if elapsed < recovery_after:
                    raise ExecutionConflictError(
                        "The active agent call has not exceeded its "
                        "recovery timeout."
                    )

                now = datetime.now(timezone.utc)
                for step in active_steps:
                    transition_execution_step(
                        step,
                        ExecutionStepStatus.FAILED,
                    )
                    step.error_details = (
                        "Execution recovery found an unrecorded agent "
                        "result; the external operation outcome is unknown."
                    )
                    step.completed_at = now

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_recovered",
            "Execution recovery completed",
            execution_id=execution_id,
            owner_id=owner_id,
        )
        self._run_pending_steps(execution_id, owner_id)
        return self.get_execution(execution_id, owner_id)

    def retry_failed_step(
        self,
        execution_id: int,
        step_id: int,
        owner_id: int,
    ) -> ExecutionRun:
        try:
            run_ref = (
                self.db.query(ExecutionRun)
                .filter(
                    ExecutionRun.id == execution_id,
                    ExecutionRun.owner_id == owner_id,
                )
                .first()
            )
            if run_ref is None:
                raise ExecutionNotFoundError("Execution not found.")

            task = (
                self.db.query(Task)
                .filter(Task.id == run_ref.task_id)
                .with_for_update()
                .first()
            )
            run = (
                self.db.query(ExecutionRun)
                .filter(ExecutionRun.id == execution_id)
                .with_for_update()
                .first()
            )
            if task is None or run is None:
                raise ExecutionNotFoundError("Execution not found.")
            if run.status != ExecutionStatus.FAILED:
                raise ExecutionConflictError(
                    "Only failed executions can be retried."
                )
            if task.status in {
                TaskStatus.COMPLETED,
                TaskStatus.CANCELLED,
            }:
                raise ExecutionConflictError(
                    "The parent task cannot be reopened for retry."
                )

            steps = (
                self.db.query(ExecutionStep)
                .filter(ExecutionStep.execution_id == execution_id)
                .order_by(ExecutionStep.step_number)
                .with_for_update()
                .all()
            )
            by_id = {step.id: step for step in steps}
            target = by_id.get(step_id)
            if target is None:
                raise ExecutionNotFoundError("Execution step not found.")
            if target.status != ExecutionStepStatus.FAILED:
                raise ExecutionConflictError(
                    "Only failed execution steps can be retried."
                )
            if target.error_details == DEPENDENCY_FAILURE:
                raise ExecutionConflictError(
                    "Retry the failed prerequisite step first."
                )
            if target.attempt_count >= self.max_attempts:
                raise ExecutionConflictError(
                    "The configured execution attempt limit has been reached."
                )

            descendants = self._find_descendants(steps, target.step_number)
            reset_steps = [target]
            reset_steps.extend(
                step
                for step in steps
                if step.step_number in descendants
                and step.status == ExecutionStepStatus.FAILED
                and step.error_details == DEPENDENCY_FAILURE
            )
            assignment_ids = {
                step.task_assignment_id for step in reset_steps
            }

            for assignment_id in assignment_ids:
                assignment = (
                    self.db.query(TaskAssignment)
                    .options(joinedload(TaskAssignment.agent))
                    .filter(TaskAssignment.id == assignment_id)
                    .with_for_update()
                    .first()
                )
                if assignment is None:
                    raise ExecutionConflictError(
                        "A required task assignment no longer exists."
                    )
                if (
                    assignment.task_id != task.id
                    or assignment.agent.owner_id != owner_id
                    or assignment.agent.status != AgentStatus.ACTIVE
                ):
                    raise ExecutionConflictError(
                        "A retry assignment is no longer authorized."
                    )
                if assignment.status == AssignmentStatus.FAILED:
                    # Explicit recovery path; ordinary agent transitions stay terminal.
                    assignment.status = AssignmentStatus.IN_PROGRESS
                    assignment.completed_at = None
                elif assignment.status not in {
                    AssignmentStatus.IN_PROGRESS,
                    AssignmentStatus.ACCEPTED,
                }:
                    raise ExecutionConflictError(
                        "A task assignment is not eligible for retry."
                    )

            for step in reset_steps:
                transition_execution_step(
                    step,
                    ExecutionStepStatus.PENDING,
                    retry=True,
                )
                step.output = None
                step.error_details = None
                step.duration_ms = None
                step.completed_at = None

            task.status = TaskStatus.IN_PROGRESS
            task.completed_at = None
            transition_execution(
                run,
                ExecutionStatus.RUNNING,
                retry=True,
            )
            run.completed_at = None
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_retry",
            "Execution step retry requested",
            execution_id=execution_id,
            execution_step_id=step_id,
            owner_id=owner_id,
        )
        self._run_pending_steps(execution_id, owner_id)
        return self.get_execution(execution_id, owner_id)

    def _get_or_create_task(
        self,
        allocation: PlanAllocation,
        owner_id: int,
        task_id: int | None,
    ) -> Task:
        if task_id is not None:
            task = (
                self.db.query(Task)
                .filter(
                    Task.id == task_id,
                    Task.user_id == owner_id,
                )
                .with_for_update()
                .first()
            )
            if task is None:
                raise ExecutionNotFoundError("Task not found.")
            if task.status in TERMINAL_TASK_STATUSES:
                raise ExecutionConflictError(
                    "Cannot execute a plan for a terminal task."
                )
            active_execution = (
                self.db.query(ExecutionRun.id)
                .filter(
                    ExecutionRun.task_id == task.id,
                    ExecutionRun.status.in_(
                        [ExecutionStatus.PENDING, ExecutionStatus.RUNNING]
                    ),
                )
                .first()
            )
            if active_execution is not None:
                raise ExecutionConflictError(
                    "The task already has an active execution."
                )
            return task

        task = Task(
            user_id=owner_id,
            title=allocation.objective[:255],
            description=allocation.objective,
        )
        self.db.add(task)
        self.db.flush()
        return task

    def _load_and_validate_agents(
        self,
        allocation: PlanAllocation,
        owner_id: int,
    ) -> dict[int, Agent]:
        agent_ids = {
            item.agent_id
            for item in allocation.allocations
            if item.agent_id is not None
        }
        agents = (
            self.db.query(Agent)
            .options(
                joinedload(Agent.capabilities),
                joinedload(Agent.permissions),
            )
            .filter(
                Agent.id.in_(agent_ids),
                Agent.owner_id == owner_id,
            )
            .all()
        )
        agent_by_id = {agent.id: agent for agent in agents}

        for item in allocation.allocations:
            agent = agent_by_id.get(item.agent_id)
            if agent is None or agent.status != AgentStatus.ACTIVE:
                raise ExecutionConflictError(
                    "An allocated agent is unavailable or not owned by you."
                )
            capabilities = {
                capability.capability
                for capability in agent.capabilities
            }
            permissions = {
                permission.permission
                for permission in agent.permissions
            }
            if not set(item.step.required_capabilities).issubset(
                capabilities
            ):
                raise ExecutionConflictError(
                    f"Agent {agent.id} no longer satisfies the step's "
                    "capability requirements."
                )
            if not set(item.step.required_permissions).issubset(
                permissions
            ):
                raise ExecutionConflictError(
                    f"Agent {agent.id} no longer satisfies the step's "
                    "permission requirements."
                )

        return agent_by_id

    def _get_or_create_assignments(
        self,
        task: Task,
        allocation: PlanAllocation,
    ) -> dict[int, TaskAssignment]:
        agent_ids = {
            item.agent_id
            for item in allocation.allocations
            if item.agent_id is not None
        }
        existing = (
            self.db.query(TaskAssignment)
            .filter(
                TaskAssignment.task_id == task.id,
                TaskAssignment.agent_id.in_(agent_ids),
            )
            .with_for_update()
            .all()
        )
        assignments = {item.agent_id: item for item in existing}

        eligible = {
            AssignmentStatus.ASSIGNED,
            AssignmentStatus.ACCEPTED,
            AssignmentStatus.IN_PROGRESS,
        }
        for agent_id in agent_ids:
            assignment = assignments.get(agent_id)
            if assignment is None:
                assignment = TaskAssignment(
                    task_id=task.id,
                    agent_id=agent_id,
                    role="Execution agent",
                )
                self.db.add(assignment)
                self.db.flush()
                assignments[agent_id] = assignment
            elif assignment.status not in eligible:
                raise ExecutionConflictError(
                    f"Agent {agent_id} has a terminal assignment for this task."
                )

        return assignments

    def _begin_execution(
        self,
        execution_id: int,
        owner_id: int,
    ) -> None:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(
                ExecutionRun.id == execution_id,
                ExecutionRun.owner_id == owner_id,
            )
            .first()
        )
        if run_ref is None:
            raise ExecutionNotFoundError("Execution not found.")

        try:
            task = (
                self.db.query(Task)
                .filter(Task.id == run_ref.task_id)
                .with_for_update()
                .first()
            )
            run = (
                self.db.query(ExecutionRun)
                .filter(ExecutionRun.id == execution_id)
                .with_for_update()
                .first()
            )
            if task is None or run is None or run.owner_id != owner_id:
                raise ExecutionNotFoundError("Execution not found.")
            if run.status != ExecutionStatus.PENDING:
                raise ExecutionConflictError(
                    "Only pending executions can be started."
                )
            if task.status in TERMINAL_TASK_STATUSES:
                raise ExecutionConflictError(
                    "The parent task is in a terminal state."
                )

            steps = (
                self.db.query(ExecutionStep)
                .filter(ExecutionStep.execution_id == execution_id)
                .order_by(ExecutionStep.task_assignment_id)
                .all()
            )
            assignment_ids = sorted({
                step.task_assignment_id for step in steps
            })
            contexts: dict[int, AgentExecutionContext] = {}
            for assignment_id in assignment_ids:
                try:
                    context = create_agent_execution_context(
                        self.db,
                        assignment_id,
                    )
                except ValueError as error:
                    raise ExecutionConflictError(
                        "An execution assignment is not eligible."
                    ) from error
                assignment = (
                    self.db.query(TaskAssignment)
                    .options(joinedload(TaskAssignment.agent))
                    .filter(TaskAssignment.id == assignment_id)
                    .first()
                )
                if (
                    assignment is None
                    or assignment.task_id != task.id
                    or assignment.agent.owner_id != owner_id
                ):
                    raise ExecutionConflictError(
                        "An execution assignment does not match its task "
                        "or owner."
                    )
                contexts[assignment_id] = context

            for assignment_id in assignment_ids:
                context = contexts[assignment_id]
                assignment = (
                    self.db.query(TaskAssignment)
                    .filter(TaskAssignment.id == assignment_id)
                    .first()
                )
                if assignment.status == AssignmentStatus.ASSIGNED:
                    update_assignment_as_agent_in_transaction(
                        self.db,
                        context,
                        AssignmentStatus.ACCEPTED,
                    )
                    self.db.flush()
                if assignment.status in {
                    AssignmentStatus.ASSIGNED,
                    AssignmentStatus.ACCEPTED,
                }:
                    update_assignment_as_agent_in_transaction(
                        self.db,
                        context,
                        AssignmentStatus.IN_PROGRESS,
                    )
                    self.db.flush()

            transition_execution(run, ExecutionStatus.RUNNING)
            run.started_at = datetime.now(timezone.utc)
            synchronize_task_status(self.db, task.id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_started",
            "Execution started",
            execution_id=execution_id,
            task_id=run_ref.task_id,
            owner_id=owner_id,
        )

    def _run_pending_steps(
        self,
        execution_id: int,
        owner_id: int,
    ) -> None:
        while True:
            run = (
                self.db.query(ExecutionRun)
                .filter(
                    ExecutionRun.id == execution_id,
                    ExecutionRun.owner_id == owner_id,
                )
                .first()
            )
            if run is None:
                raise ExecutionNotFoundError("Execution not found.")
            if run.status != ExecutionStatus.RUNNING:
                return

            steps = (
                self.db.query(ExecutionStep)
                .filter(ExecutionStep.execution_id == execution_id)
                .order_by(ExecutionStep.step_number)
                .all()
            )
            by_number = {step.step_number: step for step in steps}
            while True:
                failed_dependencies = [
                    step
                    for step in steps
                    if step.status == ExecutionStepStatus.PENDING
                    and any(
                        by_number[number].status
                        in {
                            ExecutionStepStatus.FAILED,
                            ExecutionStepStatus.CANCELLED,
                        }
                        for number in step.dependencies
                    )
                ]
                if not failed_dependencies:
                    break
                for step in failed_dependencies:
                    self._mark_dependency_failed(
                        execution_id,
                        step.id,
                        owner_id,
                    )
                steps = (
                    self.db.query(ExecutionStep)
                    .filter(ExecutionStep.execution_id == execution_id)
                    .order_by(ExecutionStep.step_number)
                    .all()
                )
                by_number = {step.step_number: step for step in steps}

            steps = (
                self.db.query(ExecutionStep)
                .filter(ExecutionStep.execution_id == execution_id)
                .order_by(ExecutionStep.step_number)
                .all()
            )
            by_number = {step.step_number: step for step in steps}
            pending = [
                step
                for step in steps
                if step.status == ExecutionStepStatus.PENDING
            ]
            if not pending:
                self._finish_execution(execution_id, owner_id)
                return

            ready = [
                step
                for step in pending
                if all(
                    by_number[number].status == ExecutionStepStatus.COMPLETED
                    for number in step.dependencies
                )
            ]
            if not ready:
                for step in pending:
                    self._mark_step_failed(
                        execution_id,
                        step.id,
                        owner_id,
                        "Execution could not resolve the step dependencies.",
                    )
                self._finish_execution(execution_id, owner_id)
                return

            requests: list[tuple[int, AgentExecutionRequest]] = []
            for step in ready:
                try:
                    request = self._prepare_step(
                        execution_id=execution_id,
                        step_id=step.id,
                        owner_id=owner_id,
                    )
                    if request is not None:
                        requests.append((step.id, request))
                except AgentExecutionError as error:
                    self._mark_step_failed(
                        execution_id,
                        step.id,
                        owner_id,
                        str(error),
                        count_attempt=True,
                    )

            if not requests:
                continue

            worker_count = min(
                self.max_parallel_steps,
                len(requests),
            )
            with ThreadPoolExecutor(max_workers=worker_count) as pool:
                future_to_step = {
                    pool.submit(self._dispatch, request): (step_id, request)
                    for step_id, request in requests
                }
                for future in as_completed(future_to_step):
                    step_id, _ = future_to_step[future]
                    outcome = future.result()
                    self._record_outcome(
                        execution_id,
                        step_id,
                        owner_id,
                        outcome,
                    )

    def _prepare_step(
        self,
        execution_id: int,
        step_id: int,
        owner_id: int,
    ) -> AgentExecutionRequest | None:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(ExecutionRun.id == execution_id)
            .first()
        )
        if run_ref is None:
            raise ExecutionNotFoundError("Execution not found.")

        try:
            task = (
                self.db.query(Task)
                .filter(Task.id == run_ref.task_id)
                .with_for_update()
                .first()
            )
            run = (
                self.db.query(ExecutionRun)
                .filter(
                    ExecutionRun.id == execution_id,
                    ExecutionRun.owner_id == owner_id,
                )
                .with_for_update()
                .first()
            )
            step = (
                self.db.query(ExecutionStep)
                .options(
                    selectinload(ExecutionStep.task_assignment)
                    .selectinload(TaskAssignment.agent)
                    .selectinload(Agent.capabilities),
                    selectinload(ExecutionStep.task_assignment)
                    .selectinload(TaskAssignment.agent)
                    .selectinload(Agent.permissions),
                )
                .filter(
                    ExecutionStep.id == step_id,
                    ExecutionStep.execution_id == execution_id,
                )
                .with_for_update()
                .first()
            )
            if task is None or run is None or step is None:
                raise ExecutionNotFoundError("Execution step not found.")
            if run.status != ExecutionStatus.RUNNING:
                return None
            if step.status != ExecutionStepStatus.PENDING:
                return None
            if task.status in TERMINAL_TASK_STATUSES:
                raise AgentExecutionError(
                    "The parent task is no longer executable."
                )

            assignment = step.task_assignment
            agent = assignment.agent
            if (
                assignment.task_id != task.id
                or assignment.agent_id != step.agent_id
                or agent.owner_id != owner_id
                or agent.status != AgentStatus.ACTIVE
            ):
                raise AgentExecutionError(
                    "The assigned agent is unavailable or unauthorized."
                )
            capabilities = {
                item.capability for item in agent.capabilities
            }
            permissions = {
                item.permission for item in agent.permissions
            }
            if not set(step.required_capabilities).issubset(capabilities):
                raise AgentExecutionError(
                    "The assigned agent no longer has the required "
                    "capabilities."
                )
            if not set(step.required_permissions).issubset(permissions):
                raise AgentExecutionError(
                    "The assigned agent no longer has the required "
                    "permissions."
                )

            try:
                execution_context = create_agent_execution_context(
                    self.db,
                    assignment.id,
                )
            except ValueError as error:
                raise AgentExecutionError(
                    "The task assignment is no longer eligible."
                ) from error

            dependency_outputs = {}
            if step.dependencies:
                dependency_steps = (
                    self.db.query(ExecutionStep)
                    .filter(
                        ExecutionStep.execution_id == execution_id,
                        ExecutionStep.step_number.in_(step.dependencies),
                    )
                    .all()
                )
                if any(
                    dependency.status != ExecutionStepStatus.COMPLETED
                    for dependency in dependency_steps
                ):
                    raise AgentExecutionError(
                        "A required step output is not available."
                    )
                dependency_outputs = {
                    str(dependency.step_number): dependency.output
                    for dependency in dependency_steps
                }

            context = dict(run.input_context)
            context["dependency_outputs"] = dependency_outputs
            step.input_context = context
            transition_execution_step(
                step,
                ExecutionStepStatus.RUNNING,
            )
            step.started_at = datetime.now(timezone.utc)
            step.completed_at = None
            step.error_details = None
            step.output = None
            step.attempt_count += 1
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_step_dispatched",
            "Execution step dispatched",
            execution_id=execution_id,
            execution_step_id=step_id,
            agent_id=step.agent_id,
        )
        return AgentExecutionRequest(
            execution_id=execution_id,
            execution_step_id=step.id,
            agent_id=step.agent_id,
            task_id=run.task_id,
            description=step.description,
            runtime_operation=step.runtime_operation,
            runtime_parameters=step.runtime_parameters,
            input_context=step.input_context,
            required_capabilities=step.required_capabilities,
            required_permissions=step.required_permissions,
            granted_permissions=sorted(execution_context.permissions),
            idempotency_key=step.idempotency_key,
        )

    def _dispatch(
        self,
        request: AgentExecutionRequest,
    ) -> _DispatchOutcome:
        started = time.perf_counter()
        last_error: AgentExecutionError | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                result = self.executor.execute(request)
            except AgentExecutionError as error:
                last_error = error
                if not error.retryable or attempt == self.max_attempts:
                    break
                time.sleep(min(0.25 * (2 ** (attempt - 1)), 2))
            except Exception as error:
                last_error = AgentExecutionError(
                    "The configured agent runtime failed unexpectedly."
                )
                last_error.__cause__ = error
                break
            else:
                try:
                    json.dumps(result.output, allow_nan=False)
                except (TypeError, ValueError, OverflowError) as error:
                    last_error = AgentExecutionError(
                        "The agent runtime returned a non-JSON result."
                    )
                    last_error.__cause__ = error
                    break

                return _DispatchOutcome(
                    result=result,
                    error=None,
                    attempts=attempt,
                    duration_ms=round(
                        (time.perf_counter() - started) * 1000
                    ),
                )

        return _DispatchOutcome(
            result=None,
            error=last_error
            or AgentExecutionError("Agent execution failed."),
            attempts=attempt,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )

    def _record_outcome(
        self,
        execution_id: int,
        step_id: int,
        owner_id: int,
        outcome: _DispatchOutcome,
    ) -> None:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(ExecutionRun.id == execution_id)
            .first()
        )
        if run_ref is None:
            raise ExecutionNotFoundError("Execution not found.")

        try:
            self.db.query(Task).filter(
                Task.id == run_ref.task_id
            ).with_for_update().first()
            run = (
                self.db.query(ExecutionRun)
                .filter(
                    ExecutionRun.id == execution_id,
                    ExecutionRun.owner_id == owner_id,
                )
                .with_for_update()
                .first()
            )
            step = (
                self.db.query(ExecutionStep)
                .filter(
                    ExecutionStep.id == step_id,
                    ExecutionStep.execution_id == execution_id,
                )
                .with_for_update()
                .first()
            )
            if run is None or step is None:
                raise ExecutionNotFoundError("Execution step not found.")
            if (
                run.status != ExecutionStatus.RUNNING
                or step.status != ExecutionStepStatus.RUNNING
            ):
                self.db.rollback()
                return

            step.attempt_count += outcome.attempts - 1
            step.duration_ms = outcome.duration_ms
            step.completed_at = datetime.now(timezone.utc)
            if outcome.error is None:
                transition_execution_step(
                    step,
                    ExecutionStepStatus.COMPLETED,
                )
                step.output = outcome.result.output
                step.error_details = None
            else:
                transition_execution_step(
                    step,
                    ExecutionStepStatus.FAILED,
                )
                step.output = None
                step.error_details = str(outcome.error)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        if outcome.error is None:
            _log_execution_event(
                logging.INFO,
                "execution_step_completed",
                "Execution step completed",
                execution_id=execution_id,
                execution_step_id=step_id,
            )
        else:
            _log_execution_event(
                logging.WARNING,
                "execution_step_failed",
                "Execution step failed",
                execution_id=execution_id,
                execution_step_id=step_id,
                error=str(outcome.error),
            )

    def _mark_dependency_failed(
        self,
        execution_id: int,
        step_id: int,
        owner_id: int,
    ) -> None:
        self._mark_step_failed(
            execution_id,
            step_id,
            owner_id,
            DEPENDENCY_FAILURE,
        )

    def _mark_step_failed(
        self,
        execution_id: int,
        step_id: int,
        owner_id: int,
        message: str,
        count_attempt: bool = False,
    ) -> None:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(ExecutionRun.id == execution_id)
            .first()
        )
        if run_ref is None:
            raise ExecutionNotFoundError("Execution not found.")

        try:
            self.db.query(Task).filter(
                Task.id == run_ref.task_id
            ).with_for_update().first()
            run = (
                self.db.query(ExecutionRun)
                .filter(
                    ExecutionRun.id == execution_id,
                    ExecutionRun.owner_id == owner_id,
                )
                .with_for_update()
                .first()
            )
            step = (
                self.db.query(ExecutionStep)
                .filter(
                    ExecutionStep.id == step_id,
                    ExecutionStep.execution_id == execution_id,
                )
                .with_for_update()
                .first()
            )
            if run is None or step is None:
                raise ExecutionNotFoundError("Execution step not found.")
            if (
                run.status != ExecutionStatus.RUNNING
                or step.status != ExecutionStepStatus.PENDING
            ):
                self.db.rollback()
                return

            transition_execution_step(
                step,
                ExecutionStepStatus.FAILED,
            )
            step.error_details = message
            if count_attempt:
                step.attempt_count += 1
            step.completed_at = datetime.now(timezone.utc)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def _finish_execution(
        self,
        execution_id: int,
        owner_id: int,
    ) -> None:
        run_ref = (
            self.db.query(ExecutionRun)
            .filter(ExecutionRun.id == execution_id)
            .first()
        )
        if run_ref is None:
            raise ExecutionNotFoundError("Execution not found.")

        try:
            task = (
                self.db.query(Task)
                .filter(Task.id == run_ref.task_id)
                .with_for_update()
                .first()
            )
            run = (
                self.db.query(ExecutionRun)
                .filter(
                    ExecutionRun.id == execution_id,
                    ExecutionRun.owner_id == owner_id,
                )
                .with_for_update()
                .first()
            )
            if task is None or run is None:
                raise ExecutionNotFoundError("Execution not found.")
            if run.status != ExecutionStatus.RUNNING:
                return

            steps = (
                self.db.query(ExecutionStep)
                .filter(ExecutionStep.execution_id == execution_id)
                .all()
            )
            if any(
                step.status
                in {
                    ExecutionStepStatus.PENDING,
                    ExecutionStepStatus.RUNNING,
                }
                for step in steps
            ):
                return

            failed_assignment_ids = {
                step.task_assignment_id
                for step in steps
                if step.status != ExecutionStepStatus.COMPLETED
            }
            assignment_ids = {
                step.task_assignment_id for step in steps
            }
            for assignment_id in sorted(assignment_ids):
                assignment = (
                    self.db.query(TaskAssignment)
                    .filter(TaskAssignment.id == assignment_id)
                    .first()
                )
                if assignment is None:
                    continue
                if assignment.status not in {
                    AssignmentStatus.IN_PROGRESS,
                    AssignmentStatus.ACCEPTED,
                }:
                    continue

                context = create_agent_execution_context(
                    self.db,
                    assignment_id,
                )
                final_status = (
                    AssignmentStatus.FAILED
                    if assignment_id in failed_assignment_ids
                    else AssignmentStatus.COMPLETED
                )
                update_assignment_as_agent_in_transaction(
                    self.db,
                    context,
                    final_status,
                )
                self.db.flush()

            final_status = (
                ExecutionStatus.FAILED
                if any(
                    step.status != ExecutionStepStatus.COMPLETED
                    for step in steps
                )
                else ExecutionStatus.COMPLETED
            )
            transition_execution(run, final_status)
            run.completed_at = datetime.now(timezone.utc)
            synchronize_task_status(self.db, task.id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        _log_execution_event(
            logging.INFO,
            "execution_finished",
            "Execution finished",
            execution_id=execution_id,
            status=run.status.value,
        )

    @staticmethod
    def _find_descendants(
        steps: list[ExecutionStep],
        step_number: int,
    ) -> set[int]:
        descendants: set[int] = set()
        changed = True
        while changed:
            changed = False
            for step in steps:
                if (
                    step.step_number not in descendants
                    and (
                        step_number in step.dependencies
                        or any(
                            dependency in descendants
                            for dependency in step.dependencies
                        )
                    )
                ):
                    descendants.add(step.step_number)
                    changed = True
        return descendants
