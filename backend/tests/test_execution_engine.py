from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_user, get_db
from app.core.config import Settings, settings
from app.main import app
from app.models import Base
from app.models.agent import Agent, AgentStatus
from app.models.agent_capability import AgentCapability
from app.models.agent_permission import AgentPermission
from app.models.execution import (
    ExecutionRun,
    ExecutionStatus,
    ExecutionStep,
    ExecutionStepStatus,
)
from app.models.task import Task, TaskStatus
from app.models.task_assignment import AssignmentStatus, TaskAssignment
from app.models.user import User, UserRole
from app.schemas.execution import AgentExecutionRequest, AgentExecutionResult
from app.schemas.planner import (
    ExecutionPlan,
    PlanStep,
    effective_step_dependencies,
)
from app.schemas.planner_allocation import PlanAllocation, StepAllocation
from app.services.agent_executor import (
    AgentExecutionError,
    HttpAgentExecutor,
    LocalAgentExecutor,
)
from app.services.execution import (
    DEPENDENCY_FAILURE,
    ExecutionConflictError,
    ExecutionService,
)
from app.services.assignment_lifecycle import (
    cancel_assignment_as_owner,
    cancel_task_as_owner,
)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    session = test_session()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def create_agent(db, owner_id, name="Worker"):
    agent = Agent(
        owner_id=owner_id,
        name=name,
        status=AgentStatus.ACTIVE,
        capabilities=[
            AgentCapability(capability="data_analysis"),
            AgentCapability(capability="report_generation"),
        ],
        permissions=[
            AgentPermission(permission="read_files"),
            AgentPermission(permission="write_files"),
            AgentPermission(permission="process_data"),
            AgentPermission(permission="generate_reports"),
        ],
    )
    db.add(agent)
    db.flush()
    return agent


def create_user(db, username):
    user = User(
        username=username,
        email=f"{username}@example.com",
        hashed_password="hashed",
        role=UserRole.AGENT_OWNER,
    )
    db.add(user)
    db.flush()
    return user


def allocation_for(agent, steps):
    allocations = [
        StepAllocation(
            step=PlanStep(
                step_number=number,
                description=description,
                required_capabilities=capabilities,
                required_permissions=permissions,
                runtime_operation=(
                    "generate_report"
                    if "report_generation" in capabilities
                    else "analyze_csv"
                ),
                depends_on=dependencies,
            ),
            agent_id=agent.id,
            agent_name=agent.name,
            allocation_status="allocated",
        )
        for (
            number,
            description,
            capabilities,
            permissions,
            dependencies,
        ) in steps
    ]
    return PlanAllocation(
        objective="Complete the sample workflow",
        expected_outcome="A verified result",
        allocations=allocations,
        total_steps=len(allocations),
        allocated_steps=len(allocations),
        unallocated_steps=0,
    )


def mark_execution_stale(db, run, *, stale_since, worker_id="crashed-worker"):
    run.status = ExecutionStatus.RUNNING
    run.started_at = stale_since
    run.completed_at = None
    run.worker_id = worker_id
    run.heartbeat_at = stale_since
    run.lease_expires_at = stale_since
    run.task.status = TaskStatus.IN_PROGRESS
    run.task.completed_at = None
    for assignment in run.task.assignments:
        assignment.status = AssignmentStatus.IN_PROGRESS
        assignment.completed_at = None
    for step in run.steps:
        step.status = ExecutionStepStatus.RUNNING
        step.started_at = stale_since
        step.completed_at = None
        step.output = None
        step.lease_expires_at = stale_since
        step.attempt_count = max(step.attempt_count, 1)
    db.commit()


class RecordingExecutor:
    def __init__(self, handler=None):
        self.handler = handler
        self.requests = []

    def is_operation_retry_safe(self, operation):
        return False

    def execute(self, request: AgentExecutionRequest):
        self.requests.append(request)
        if self.handler is not None:
            return self.handler(request)
        return AgentExecutionResult(
            output={"step": request.execution_step_id},
            duration_ms=5,
        )


class RetrySafeRecordingExecutor(RecordingExecutor):
    def is_operation_retry_safe(self, operation):
        return True


def test_execution_passes_dependency_outputs_and_syncs_lifecycle(db):
    user = create_user(db, "owner")
    agent = create_agent(db, user.id)
    allocation = allocation_for(
        agent,
        [
            (1, "Read data", ["data_analysis"], ["read_files"], []),
            (
                2,
                "Summarize data",
                ["report_generation"],
                ["write_files"],
                [1],
            ),
        ],
    )
    executor = RecordingExecutor(
        lambda request: AgentExecutionResult(
            output={"step_number": request.execution_step_id},
            duration_ms=7,
        )
    )

    run = ExecutionService(db, executor=executor).start_execution(
        allocation=allocation,
        owner_id=user.id,
        input_context={"dataset": "sales.csv"},
    )

    assert run.status == ExecutionStatus.COMPLETED
    assert all(
        step.status is ExecutionStepStatus.COMPLETED
        for step in run.steps
    )
    assert executor.requests[0].input_context == {
        "dataset": "sales.csv",
        "dependency_outputs": {},
    }
    assert executor.requests[1].input_context["dependency_outputs"] == {
        "1": {"step_number": run.steps[0].id}
    }
    assert run.steps[1].attempt_count == 1
    assert run.steps[1].duration_ms >= 0
    assert run.task.status == TaskStatus.COMPLETED
    assert run.task.assignments[0].status == AssignmentStatus.COMPLETED


def test_independent_steps_run_in_parallel(db):
    user = create_user(db, "parallel_owner")
    agent = create_agent(db, user.id)
    allocation = allocation_for(
        agent,
        [
            (1, "First independent job", [], [], []),
            (2, "Second independent job", [], [], []),
        ],
    )
    state = {"active": 0, "max_active": 0}
    lock = Lock()

    def execute(request):
        with lock:
            state["active"] += 1
            state["max_active"] = max(
                state["max_active"],
                state["active"],
            )
        time.sleep(0.05)
        with lock:
            state["active"] -= 1
        return AgentExecutionResult(output={"ok": True}, duration_ms=50)

    run = ExecutionService(
        db,
        executor=RecordingExecutor(execute),
        max_parallel_steps=2,
    ).start_execution(allocation, user.id)

    assert run.status == ExecutionStatus.COMPLETED
    assert state["max_active"] == 2


def test_failure_marks_dependent_step_failed_but_runs_independent_work(db):
    user = create_user(db, "failure_owner")
    agent = create_agent(db, user.id)
    allocation = allocation_for(
        agent,
        [
            (1, "Failing step", [], [], []),
            (2, "Dependent step", [], [], [1]),
            (3, "Independent step", [], [], []),
        ],
    )

    def execute(request):
        if request.description == "Failing step":
            raise AgentExecutionError("Configured runtime failed.")
        return AgentExecutionResult(output={"ok": True}, duration_ms=2)

    run = ExecutionService(
        db,
        executor=RecordingExecutor(execute),
    ).start_execution(allocation, user.id)

    by_number = {step.step_number: step for step in run.steps}
    assert run.status == ExecutionStatus.FAILED
    assert by_number[1].status == ExecutionStepStatus.FAILED
    assert by_number[2].status == ExecutionStepStatus.FAILED
    assert by_number[2].error_details == DEPENDENCY_FAILURE
    assert by_number[3].status == ExecutionStepStatus.COMPLETED
    assert run.task.status == TaskStatus.FAILED


def test_retry_reopens_failed_assignment_and_resumes_dependents(db):
    user = create_user(db, "retry_owner")
    agent = create_agent(db, user.id)
    allocation = allocation_for(
        agent,
        [
            (1, "Retryable step", [], [], []),
            (2, "Dependent step", [], [], [1]),
            (3, "Transitive dependent", [], [], [2]),
        ],
    )
    calls = {"count": 0}

    def execute(request):
        calls["count"] += 1
        if calls["count"] == 1:
            raise AgentExecutionError("Temporary failure.")
        return AgentExecutionResult(output={"done": True}, duration_ms=1)

    service = ExecutionService(
        db,
        executor=RecordingExecutor(execute),
        max_attempts=2,
    )
    failed_run = service.start_execution(allocation, user.id)
    failed_step = next(
        step for step in failed_run.steps if step.step_number == 1
    )

    completed_run = service.retry_failed_step(
        failed_run.id,
        failed_step.id,
        user.id,
    )

    assert completed_run.status == ExecutionStatus.COMPLETED
    assert all(
        step.status == ExecutionStepStatus.COMPLETED
        for step in completed_run.steps
    )
    assert completed_run.task.status == TaskStatus.COMPLETED
    assert completed_run.steps[0].attempt_count == 2


def test_recovery_marks_stale_inflight_result_unknown(db):
    user = create_user(db, "recovery_owner")
    agent = create_agent(db, user.id)
    allocation = allocation_for(
        agent,
        [(1, "Possibly completed remotely", [], [], [])],
    )
    run = ExecutionService(
        db,
        executor=RecordingExecutor(
            lambda request: AgentExecutionResult(
                output={"done": True},
                duration_ms=1,
            )
        ),
    ).start_execution(allocation, user.id)
    step = run.steps[0]
    stale_since = datetime.now(timezone.utc) - timedelta(minutes=10)
    run.status = ExecutionStatus.RUNNING
    run.completed_at = None
    step.status = ExecutionStepStatus.RUNNING
    step.started_at = stale_since
    step.completed_at = None
    step.output = None
    run.task.status = TaskStatus.IN_PROGRESS
    run.task.completed_at = None
    run.task.assignments[0].status = AssignmentStatus.IN_PROGRESS
    run.task.assignments[0].completed_at = None
    db.commit()

    recovered = ExecutionService(
        db,
        executor=RecordingExecutor(),
    ).recover_execution(run.id, user.id)

    assert recovered.status == ExecutionStatus.FAILED
    assert recovered.steps[0].status == ExecutionStepStatus.FAILED
    assert "outcome is unknown" in recovered.steps[0].error_details
    assert recovered.steps[0].outcome_unknown is True


def test_restart_recovers_expired_lease_and_retries_safe_local_work(db):
    user = create_user(db, "restart_owner")
    agent = create_agent(db, user.id)
    allocation = allocation_for(
        agent,
        [(1, "Analyze local CSV", ["data_analysis"], ["process_data"], [])],
    )
    allocation.allocations[0].step.runtime_parameters = {
        "amount_column": "amount",
        "group_by_column": "product",
        "identify_highest_selling_product": True,
    }
    csv_data = "product,amount\nLaptop,8000\nMouse,600\n"
    run = ExecutionService(db).create_execution(
        allocation,
        user.id,
        input_context={"csv_data": csv_data},
    )
    stale_since = datetime.now(timezone.utc) - timedelta(minutes=2)
    mark_execution_stale(db, run, stale_since=stale_since)

    restarted_worker = ExecutionService(
        db,
        executor=LocalAgentExecutor(),
        max_attempts=2,
        worker_id="restarted-worker",
        lease_seconds=3,
    )
    recovered_count = restarted_worker.recover_stale_executions(limit=1)
    recovered = restarted_worker.get_execution(run.id, user.id)

    assert recovered_count == 1
    assert recovered.status == ExecutionStatus.COMPLETED
    assert recovered.steps[0].status == ExecutionStepStatus.COMPLETED
    assert recovered.steps[0].attempt_count == 2
    assert recovered.steps[0].output["highest_selling_product"] == {
        "product": "Laptop",
        "total": "8000",
    }
    assert recovered.worker_id is None
    assert recovered.lease_expires_at is None


def test_recovery_does_not_exceed_the_step_attempt_limit(db):
    user = create_user(db, "attempt_limit_owner")
    agent = create_agent(db, user.id)
    run = ExecutionService(db).create_execution(
        allocation_for(
            agent,
            [(1, "Safe retry with one attempt left", [], [], [])],
        ),
        user.id,
    )
    mark_execution_stale(
        db,
        run,
        stale_since=datetime.now(timezone.utc) - timedelta(minutes=2),
    )
    calls = []

    def fail_retry(request):
        calls.append(request.execution_step_id)
        raise AgentExecutionError(
            "The idempotent runtime timed out.",
            retryable=True,
            outcome_unknown=True,
        )

    service = ExecutionService(
        db,
        executor=RetrySafeRecordingExecutor(fail_retry),
        max_attempts=2,
        worker_id="attempt-limited-recovery",
        lease_seconds=3,
    )
    assert service.recover_stale_executions(limit=1) == 1
    recovered = service.get_execution(run.id, user.id)

    assert recovered.status == ExecutionStatus.FAILED
    assert recovered.steps[0].attempt_count == 2
    assert recovered.steps[0].outcome_unknown is True
    assert len(calls) == 1


def test_recovery_does_not_claim_a_worker_with_a_valid_lease(db):
    user = create_user(db, "active_lease_owner")
    agent = create_agent(db, user.id)
    run = ExecutionService(db).create_execution(
        allocation_for(agent, [(1, "Still running", [], [], [])]),
        user.id,
    )
    now = datetime.now(timezone.utc)
    run.status = ExecutionStatus.RUNNING
    run.started_at = now - timedelta(minutes=2)
    run.worker_id = "live-worker"
    run.heartbeat_at = now
    run.lease_expires_at = now + timedelta(minutes=1)
    run.steps[0].status = ExecutionStepStatus.RUNNING
    run.steps[0].started_at = now - timedelta(minutes=2)
    run.steps[0].lease_expires_at = now + timedelta(minutes=1)
    db.commit()

    recovered = ExecutionService(
        db,
        executor=RecordingExecutor(),
        worker_id="replacement-worker",
        lease_seconds=3,
    ).recover_stale_executions(limit=1)

    assert recovered == 0
    assert run.worker_id == "live-worker"
    assert run.steps[0].status == ExecutionStepStatus.RUNNING


def test_recovery_detects_an_expired_step_lease(db):
    user = create_user(db, "expired_step_lease_owner")
    agent = create_agent(db, user.id)
    run = ExecutionService(db).create_execution(
        allocation_for(agent, [(1, "Expired step", [], [], [])]),
        user.id,
    )
    now = datetime.now(timezone.utc)
    stale_since = now - timedelta(minutes=2)
    mark_execution_stale(db, run, stale_since=stale_since)
    run.heartbeat_at = now
    run.lease_expires_at = now + timedelta(minutes=1)
    db.commit()

    recovered = ExecutionService(
        db,
        executor=RecordingExecutor(),
        worker_id="step-lease-recovery",
        lease_seconds=3,
    ).recover_stale_executions(limit=1)

    assert recovered == 1
    assert run.status == ExecutionStatus.FAILED
    assert run.steps[0].outcome_unknown is True


def test_unknown_http_outcome_is_not_replayed_or_manually_retried(
    db,
    monkeypatch,
):
    monkeypatch.setattr(settings, "agent_runtime_idempotent_operations", set())
    user = create_user(db, "unknown_outcome_owner")
    agent = create_agent(db, user.id)
    run = ExecutionService(db).create_execution(
        allocation_for(
            agent,
            [(1, "Generate report remotely", ["report_generation"], [], [])],
        ),
        user.id,
    )
    mark_execution_stale(
        db,
        run,
        stale_since=datetime.now(timezone.utc) - timedelta(minutes=2),
    )
    calls = []

    def reject_unexpected_replay(request):
        calls.append(request)
        raise AssertionError("An unknown external operation was replayed.")

    service = ExecutionService(
        db,
        executor=HttpAgentExecutor(
            runtime_url="https://runtime.example/v1",
            transport=httpx.MockTransport(reject_unexpected_replay),
        ),
        worker_id="replacement-worker",
        lease_seconds=3,
    )
    assert service.recover_stale_executions(limit=1) == 1
    recovered = service.get_execution(run.id, user.id)

    assert recovered.status == ExecutionStatus.FAILED
    assert recovered.steps[0].status == ExecutionStepStatus.FAILED
    assert recovered.steps[0].outcome_unknown is True
    assert calls == []
    with pytest.raises(
        ExecutionConflictError,
        match="outcome is unknown",
    ):
        service.retry_failed_step(
            recovered.id,
            recovered.steps[0].id,
            user.id,
        )


def test_allowlisted_http_operation_is_replayed_with_stable_key(
    db,
    monkeypatch,
):
    monkeypatch.setattr(
        settings,
        "agent_runtime_idempotent_operations",
        {"generate_report"},
    )
    user = create_user(db, "idempotent_runtime_owner")
    agent = create_agent(db, user.id)
    run = ExecutionService(db).create_execution(
        allocation_for(
            agent,
            [(1, "Idempotent remote report", ["report_generation"], [], [])],
        ),
        user.id,
    )
    step_id = run.steps[0].id
    stable_key = run.steps[0].idempotency_key
    mark_execution_stale(
        db,
        run,
        stale_since=datetime.now(timezone.utc) - timedelta(minutes=2),
    )
    observed_keys = []

    def respond(request):
        observed_keys.append(request.headers["Idempotency-Key"])
        return httpx.Response(200, json={"success": True, "output": {}})

    service = ExecutionService(
        db,
        executor=HttpAgentExecutor(
            runtime_url="https://runtime.example/v1",
            transport=httpx.MockTransport(respond),
        ),
        max_attempts=2,
        worker_id="idempotent-runtime-recovery",
        lease_seconds=3,
    )
    assert service.recover_stale_executions(limit=1) == 1
    recovered = service.get_execution(run.id, user.id)

    assert recovered.status == ExecutionStatus.COMPLETED
    assert recovered.steps[0].id == step_id
    assert recovered.steps[0].attempt_count == 2
    assert observed_keys == [stable_key]


def test_concurrent_workers_claim_an_execution_only_once(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'worker-claims.db'}",
        connect_args={"check_same_thread": False, "timeout": 5},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        bind=engine,
    )
    first_entered_runtime = Event()
    release_runtime = Event()
    calls = []
    execution_ids = []

    def execute_once(request):
        calls.append(request.execution_step_id)
        first_entered_runtime.set()
        if not release_runtime.wait(timeout=5):
            raise AssertionError("Test did not release the runtime call.")
        return AgentExecutionResult(output={"ok": True}, duration_ms=1)

    executor = RecordingExecutor(execute_once)
    setup_db = session_factory()
    try:
        user = create_user(setup_db, "concurrent_worker_owner")
        agent = create_agent(setup_db, user.id)
        created_run = ExecutionService(
            setup_db,
            executor=executor,
        ).create_execution(
            allocation_for(agent, [(1, "Only one dispatch", [], [], [])]),
            user.id,
        )
        execution_ids.append(created_run.id)
        setup_db.close()

        def run_first_worker():
            worker_db = session_factory()
            try:
                return ExecutionService(
                    worker_db,
                    executor=executor,
                    worker_id="worker-one",
                    session_factory=session_factory,
                    lease_seconds=3,
                ).run_next_pending_execution()
            finally:
                worker_db.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            first_worker = pool.submit(run_first_worker)
            assert first_entered_runtime.wait(timeout=5)
            first_db = session_factory()
            try:
                first_heartbeat = first_db.get(
                    ExecutionRun,
                    execution_ids[0],
                ).heartbeat_at
            finally:
                first_db.close()
            time.sleep(3.2)

            second_db = session_factory()
            try:
                second_service = ExecutionService(
                    second_db,
                    executor=executor,
                    worker_id="worker-two",
                    session_factory=session_factory,
                    lease_seconds=3,
                )
                second_recovered = (
                    second_service.recover_stale_executions(limit=1)
                )
                second_claimed = second_service.run_next_pending_execution()
                latest_run = second_db.get(ExecutionRun, execution_ids[0])
                latest_heartbeat = latest_run.heartbeat_at
            finally:
                second_db.close()
            release_runtime.set()
            assert first_worker.result(timeout=5) is True

        assert second_claimed is False
        assert second_recovered == 0
        assert ExecutionService._utc(latest_heartbeat) > (
            ExecutionService._utc(first_heartbeat)
        )
        assert len(calls) == 1
    finally:
        release_runtime.set()
        setup_db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_cancel_execution_cancels_task_assignments_and_steps(db):
    user = create_user(db, "cancel_owner")
    agent = create_agent(db, user.id)
    task = Task(
        user_id=user.id,
        title="Cancel me",
        description="A pending execution task",
    )
    db.add(task)
    db.flush()
    assignment = TaskAssignment(
        task_id=task.id,
        agent_id=agent.id,
        role="Execution agent",
    )
    db.add(assignment)
    db.flush()
    run = ExecutionRun(
        task_id=task.id,
        owner_id=user.id,
        objective="Cancel me",
        plan_snapshot={},
        input_context={},
    )
    db.add(run)
    db.flush()
    step = ExecutionStep(
        execution_id=run.id,
        task_assignment_id=assignment.id,
        agent_id=agent.id,
        step_number=1,
        description="Pending step",
        dependencies=[],
        required_capabilities=[],
        required_permissions=[],
        input_context={},
        idempotency_key="cancel-test-step",
    )
    db.add(step)
    db.commit()

    cancelled = ExecutionService(
        db,
        executor=RecordingExecutor(),
    ).cancel_execution(run.id, user.id)

    assert cancelled.status is ExecutionStatus.CANCELLED
    assert cancelled.steps[0].status is ExecutionStepStatus.CANCELLED
    assert cancelled.task.status is TaskStatus.CANCELLED
    assert cancelled.task.assignments[0].status is AssignmentStatus.CANCELLED


def create_running_execution_records(db, user, agent):
    task = Task(
        user_id=user.id,
        title="Active task",
        description="A task with an active execution",
        status=TaskStatus.IN_PROGRESS,
    )
    db.add(task)
    db.flush()
    assignment = TaskAssignment(
        task_id=task.id,
        agent_id=agent.id,
        role="Execution agent",
        status=AssignmentStatus.IN_PROGRESS,
    )
    db.add(assignment)
    db.flush()
    run = ExecutionRun(
        task_id=task.id,
        owner_id=user.id,
        objective="Active task",
        status=ExecutionStatus.RUNNING,
        plan_snapshot={},
        input_context={},
    )
    db.add(run)
    db.flush()
    step = ExecutionStep(
        execution_id=run.id,
        task_assignment_id=assignment.id,
        agent_id=agent.id,
        step_number=1,
        description="In-flight step",
        dependencies=[],
        required_capabilities=[],
        required_permissions=[],
        status=ExecutionStepStatus.RUNNING,
        input_context={},
        idempotency_key=f"active-step-{run.id}",
    )
    db.add(step)
    db.commit()
    return task, assignment, run, step


def test_task_cancellation_also_cancels_active_execution(db):
    user = create_user(db, "task_cancel_owner")
    agent = create_agent(db, user.id)
    task, assignment, run, step = create_running_execution_records(
        db,
        user,
        agent,
    )

    cancel_task_as_owner(db, task.id, user.id)
    db.refresh(run)
    db.refresh(step)

    assert run.status is ExecutionStatus.CANCELLED
    assert step.status is ExecutionStepStatus.CANCELLED
    assert assignment.status is AssignmentStatus.CANCELLED


def test_assignment_cancellation_cancels_its_active_execution_step(db):
    user = create_user(db, "assignment_cancel_owner")
    agent = create_agent(db, user.id)
    task, assignment, run, step = create_running_execution_records(
        db,
        user,
        agent,
    )

    cancel_assignment_as_owner(
        db,
        task_id=task.id,
        assignment_id=assignment.id,
        owner_id=user.id,
    )
    db.refresh(run)
    db.refresh(step)

    assert run.status is ExecutionStatus.FAILED
    assert step.status is ExecutionStepStatus.CANCELLED


def test_owner_cannot_execute_another_users_agent(db):
    owner = create_user(db, "first_owner")
    other_owner = create_user(db, "second_owner")
    foreign_agent = create_agent(db, other_owner.id)
    allocation = allocation_for(
        foreign_agent,
        [(1, "Work", [], [], [])],
    )

    with pytest.raises(
        ExecutionConflictError,
        match="not owned by you",
    ):
        ExecutionService(
            db,
            executor=RecordingExecutor(),
        ).start_execution(allocation, owner.id)

    assert db.query(ExecutionRun).count() == 0


def test_http_executor_sends_authenticated_idempotent_request():
    observed = {}

    def respond(request):
        observed["url"] = str(request.url)
        observed["authorization"] = request.headers["Authorization"]
        observed["idempotency_key"] = request.headers["Idempotency-Key"]
        observed["payload"] = request.read().decode()
        return httpx.Response(
            200,
            json={"success": True, "output": {"report": "ready"}},
        )

    executor = HttpAgentExecutor(
        runtime_url="https://runtime.example/v1",
        api_key="runtime-token",
        transport=httpx.MockTransport(respond),
    )
    result = executor.execute(
        AgentExecutionRequest(
            execution_id=12,
            execution_step_id=34,
            agent_id=5,
            task_id=8,
            description="Generate report",
            input_context={},
            required_capabilities=["report_generation"],
            required_permissions=["write_files"],
            idempotency_key="stable-step-key",
        )
    )

    assert observed["url"] == "https://runtime.example/v1/execute"
    assert observed["authorization"] == "Bearer runtime-token"
    assert observed["idempotency_key"] == "stable-step-key"
    assert '"execution_id":12' in observed["payload"]
    assert result.output == {"report": "ready"}


def test_http_executor_marks_timeout_as_an_unknown_outcome():
    def time_out(request):
        raise httpx.ReadTimeout("runtime request timed out", request=request)

    executor = HttpAgentExecutor(
        runtime_url="https://runtime.example/v1",
        api_key="runtime-token",
        timeout_seconds=0.1,
        transport=httpx.MockTransport(time_out),
    )

    with pytest.raises(AgentExecutionError) as raised:
        executor.execute(
            AgentExecutionRequest(
                execution_id=1,
                execution_step_id=2,
                agent_id=3,
                task_id=4,
                description="Call the external runtime",
                input_context={},
                required_capabilities=[],
                required_permissions=[],
                idempotency_key="timeout-step-key",
            )
        )

    assert raised.value.retryable is True
    assert raised.value.outcome_unknown is True


def test_http_executor_fails_closed_without_runtime(monkeypatch):
    monkeypatch.setattr(settings, "agent_runtime_url", None)
    monkeypatch.setattr(settings, "agent_runtime_api_key", None)
    executor = HttpAgentExecutor(runtime_url=None, api_key=None)

    with pytest.raises(
        AgentExecutionError,
        match="No agent execution runtime is configured",
    ):
        executor.execute(
            AgentExecutionRequest(
                execution_id=1,
                execution_step_id=1,
                agent_id=1,
                task_id=1,
                description="Work",
                input_context={},
                required_capabilities=[],
                required_permissions=[],
                idempotency_key="step-key",
            )
        )


def test_local_runtime_rejects_unimplemented_operations_and_permissions():
    executor = LocalAgentExecutor()
    request = AgentExecutionRequest(
        execution_id=1,
        execution_step_id=1,
        agent_id=1,
        task_id=1,
        description="Analyze CSV",
        runtime_operation="analyze_csv",
        input_context={"csv_data": "month,amount\nJanuary,10\n"},
        required_capabilities=["data_analysis"],
        required_permissions=["process_data"],
        granted_permissions=[],
        idempotency_key="local-step",
    )

    with pytest.raises(AgentExecutionError, match="does not have"):
        executor.execute(request)

    with pytest.raises(
        AgentExecutionError,
        match="does not support this operation",
    ):
        executor.execute(
            request.model_copy(
                update={
                    "runtime_operation": None,
                    "granted_permissions": ["process_data"],
                }
            )
        )


def test_local_runtime_groups_csv_by_configured_product():
    executor = LocalAgentExecutor()
    request = AgentExecutionRequest(
        execution_id=1,
        execution_step_id=1,
        agent_id=1,
        task_id=1,
        description="Analyze product sales",
        runtime_operation="analyze_csv",
        runtime_parameters={
            "amount_column": "amount",
            "group_by_column": "product",
            "identify_highest_selling_product": True,
        },
        input_context={
            "csv_data": (
                "product,amount\n"
                "Laptop,5000\n"
                "Phone,2500\n"
                "Laptop,3000\n"
                "Tablet,1500\n"
            )
        },
        required_capabilities=["data_analysis"],
        required_permissions=["process_data"],
        granted_permissions=["process_data"],
        idempotency_key="product-sales",
    )

    output = executor.execute(request).output

    assert output["group_by_column"] == "product"
    assert output["group_totals"] == {
        "Laptop": "8000",
        "Phone": "2500",
        "Tablet": "1500",
    }
    assert output["total"] == "12000"
    assert output["average"] == "3000"
    assert output["highest_selling_product"] == {
        "product": "Laptop",
        "total": "8000",
    }


def test_local_runtime_rejects_unknown_csv_parameter():
    executor = LocalAgentExecutor()
    request = AgentExecutionRequest(
        execution_id=1,
        execution_step_id=1,
        agent_id=1,
        task_id=1,
        description="Analyze product sales",
        runtime_operation="analyze_csv",
        runtime_parameters={
            "amount_column": "amount",
            "group_by_column": "product",
            "identify_highest_selling_product": True,
            "include_inventory": True,
        },
        input_context={
            "csv_data": "product,amount\nLaptop,8000\n"
        },
        required_capabilities=["data_analysis"],
        required_permissions=["process_data"],
        granted_permissions=["process_data"],
        idempotency_key="unsupported-csv-option",
    )

    with pytest.raises(
        AgentExecutionError,
        match="received unsupported parameters",
    ):
        executor.execute(request)


def test_local_runtime_groups_by_product_when_month_is_unavailable():
    executor = LocalAgentExecutor()
    request = AgentExecutionRequest(
        execution_id=1,
        execution_step_id=1,
        agent_id=1,
        task_id=1,
        description="Analyze product sales",
        runtime_operation="analyze_csv",
        input_context={
            "csv_data": "product,amount\nWidget,10\nGadget,5\n"
        },
        required_capabilities=["data_analysis"],
        required_permissions=["process_data"],
        granted_permissions=["process_data"],
        idempotency_key="product-default",
    )

    output = executor.execute(request).output

    assert output["group_by_column"] == "product"
    assert output["group_totals"] == {"Gadget": "5", "Widget": "10"}


def test_local_runtime_identifies_highest_selling_product():
    executor = LocalAgentExecutor()
    analysis = {
        "operation": "analyze_csv",
        "row_count": 3,
        "columns": ["product", "amount"],
        "amount_column": "amount",
        "group_by_column": "product",
        "total": "10600",
        "average": "2120",
        "group_totals": {
            "Gadget": "3000",
            "Gizmo": "2100",
            "Widget": "5500",
        },
        "highest_selling_product": {
            "product": "Widget",
            "total": "5500",
        },
    }
    request = AgentExecutionRequest(
        execution_id=1,
        execution_step_id=2,
        agent_id=2,
        task_id=1,
        description="Report product sales",
        runtime_operation="generate_report",
        input_context={"dependency_outputs": {"1": analysis}},
        required_capabilities=["report_generation"],
        required_permissions=["generate_reports"],
        granted_permissions=["generate_reports"],
        idempotency_key="product-report",
    )

    output = executor.execute(request).output

    assert output["highest_value_group"] == {
        "column": "product",
        "value": "Widget",
        "total": "5500",
    }
    assert "Highest-selling product: Widget (5500)" in output["report"]


def test_execution_api_hides_other_owners_execution(db):
    owner = create_user(db, "api_owner")
    other_owner = create_user(db, "api_other")
    agent = create_agent(db, other_owner.id)
    allocation = allocation_for(
        agent,
        [(1, "Work", [], [], [])],
    )
    run = ExecutionService(
        db,
        executor=RecordingExecutor(),
    ).start_execution(allocation, other_owner.id)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        response = TestClient(app).get(
            f"/api/v1/executions/{run.id}"
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 404


def test_execution_api_persists_missing_runtime_as_failure(
    db,
    monkeypatch,
):
    owner = create_user(db, "no_runtime_owner")
    agent = create_agent(db, owner.id)
    allocation = allocation_for(
        agent,
        [(1, "Work", [], [], [])],
    )

    monkeypatch.setattr(settings, "agent_runtime_url", None)
    monkeypatch.setattr(settings, "agent_runtime_api_key", None)
    monkeypatch.setattr(settings, "agent_runtime_provider", "http")

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        response = TestClient(app).post(
            "/api/v1/executions/",
            json={"allocation": allocation.model_dump(mode="json")},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "pending"

    assert ExecutionService(db).run_next_pending_execution()
    failed_run = ExecutionService(db).get_execution(
        body["id"],
        owner.id,
    )
    assert failed_run.status is ExecutionStatus.FAILED
    assert failed_run.steps[0].status is ExecutionStepStatus.FAILED
    assert "No agent execution runtime is configured" in (
        failed_run.steps[0].error_details
    )


def test_local_runtime_executes_csv_analysis_and_report_end_to_end(
    db,
    monkeypatch,
):
    monkeypatch.setattr(settings, "agent_runtime_provider", "local")
    user = create_user(db, "local_runtime_owner")
    owner_id = user.id
    analyst = create_agent(db, owner_id, "Analyst")
    report_agent = create_agent(db, owner_id, "Reporter")
    allocation = PlanAllocation(
        objective="Analyze sales and produce a report",
        expected_outcome="Sales report with actual totals",
        allocations=[
            StepAllocation(
                step=PlanStep(
                    step_number=1,
                    description="Calculate sales totals by product",
                    required_capabilities=["data_analysis"],
                    required_permissions=["process_data"],
                    runtime_operation="analyze_csv",
                    runtime_parameters={
                        "amount_column": "amount",
                        "group_by_column": "product",
                        "identify_highest_selling_product": True,
                    },
                    depends_on=[],
                ),
                agent_id=analyst.id,
                agent_name=analyst.name,
                allocation_status="allocated",
            ),
            StepAllocation(
                step=PlanStep(
                    step_number=2,
                    description="Sales performance report",
                    required_capabilities=["report_generation"],
                    required_permissions=["generate_reports"],
                    runtime_operation="generate_report",
                    depends_on=[1],
                ),
                agent_id=report_agent.id,
                agent_name=report_agent.name,
                allocation_status="allocated",
            ),
        ],
        total_steps=2,
        allocated_steps=2,
        unallocated_steps=0,
    )
    input_context = {
        "csv_data": (
            "month,product,amount\n"
            "January,Laptop,5000\n"
            "January,Phone,2500\n"
            "February,Laptop,3000\n"
            "February,Tablet,1500\n"
        )
    }

    def override_db():
        yield db
        db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).post(
            "/api/v1/executions/",
            json={
                "allocation": allocation.model_dump(mode="json"),
                "input_context": input_context,
            },
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    assert response.json()["status"] == "pending"

    worker_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db.get_bind(),
    )()
    try:
        assert (
            worker_session.query(ExecutionRun)
            .filter(ExecutionRun.id == run_id)
            .one()
            .status
            is ExecutionStatus.PENDING
        )
        assert ExecutionService(
            worker_session
        ).run_next_pending_execution()
        run = ExecutionService(worker_session).get_execution(
            run_id,
            owner_id,
        )
    finally:
        worker_session.close()

    assert run.status is ExecutionStatus.COMPLETED, [
        (step.step_number, step.error_details) for step in run.steps
    ]
    analysis, report_result = sorted(
        run.steps,
        key=lambda step: step.step_number,
    )
    assert analysis.output == {
        "operation": "analyze_csv",
        "row_count": 4,
        "columns": ["month", "product", "amount"],
        "amount_column": "amount",
        "group_by_column": "product",
        "total": "12000",
        "average": "3000",
        "group_totals": {
            "Laptop": "8000",
            "Phone": "2500",
            "Tablet": "1500",
        },
        "highest_selling_product": {
            "product": "Laptop",
            "total": "8000",
        },
    }
    assert report_result.input_context["dependency_outputs"]["1"] == (
        analysis.output
    )
    assert "Rows analyzed: 4" in report_result.output["report"]
    assert "Total amount: 12000" in report_result.output["report"]
    assert "Average amount: 3000" in report_result.output["report"]
    assert "Laptop: 8000" in report_result.output["report"]
    assert "Phone: 2500" in report_result.output["report"]
    assert "Tablet: 1500" in report_result.output["report"]
    assert (
        "Highest-selling product: Laptop (8000)"
        in report_result.output["report"]
    )
    assert report_result.output["highest_value_group"] == {
        "column": "product",
        "value": "Laptop",
        "total": "8000",
    }
    assert report_result.status is ExecutionStepStatus.COMPLETED


def test_planner_endpoint_queues_plan_for_local_runtime(
    db,
    monkeypatch,
):
    import app.api.v1.endpoints.planner as planner_endpoint

    owner = create_user(db, "planner_runtime_owner")
    owner_id = owner.id
    agent = create_agent(db, owner_id, "Sales agent")
    plan = ExecutionPlan(
        objective="Analyze sales and produce a report",
        expected_outcome="Sales report",
        steps=[
            PlanStep(
                step_number=1,
                description="Analyze CSV sales",
                required_capabilities=["data_analysis"],
                required_permissions=["process_data"],
                runtime_operation="analyze_csv",
                runtime_parameters={"amount_column": "amount"},
                depends_on=[],
            ),
            PlanStep(
                step_number=2,
                description="Create sales report",
                required_capabilities=["report_generation"],
                required_permissions=["generate_reports"],
                runtime_operation="generate_report",
                depends_on=[1],
            ),
        ],
    )
    from app.services.planner_allocation import allocate_plan

    allocation_probe = allocate_plan(db, plan, owner_id)
    assert allocation_probe.unallocated_steps == 0, allocation_probe
    db.commit()

    class StubPlannerService:
        def __init__(self, provider):
            self.provider = provider

        def create_plan(self, objective):
            assert objective == plan.objective
            return plan

    monkeypatch.setattr(
        planner_endpoint,
        "GroqPlannerProvider",
        lambda: object(),
    )
    monkeypatch.setattr(
        planner_endpoint,
        "PlannerService",
        StubPlannerService,
    )
    monkeypatch.setattr(settings, "agent_runtime_provider", "local")

    def override_db():
        yield db
        db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        response = TestClient(app).post(
            "/api/v1/planner/generate-allocate-and-execute",
            json={
                "objective": plan.objective,
                "input_context": {
                    "csv_data": "month,amount\nJanuary,20\nFebruary,30\n"
                },
            },
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    worker_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db.get_bind(),
    )()
    try:
        assert ExecutionService(
            worker_session
        ).run_next_pending_execution()
        run = ExecutionService(worker_session).get_execution(
            run_id,
            owner_id,
        )
        assert run.status is ExecutionStatus.COMPLETED
        report_step = next(
            step for step in run.steps if step.step_number == 2
        )
        assert "Total amount: 50" in report_step.output["report"]
    finally:
        worker_session.close()


def test_phase9_planner_worker_trust_workflow_without_groq(
    db,
    monkeypatch,
):
    monkeypatch.setattr(settings, "agent_runtime_provider", "local")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    owner = create_user(db, "phase9_workflow_owner")

    def register_agent(client, name, capability, permission):
        response = client.post(
            "/api/v1/agents/register",
            json={
                "name": name,
                "description": f"Phase 9 {name.lower()}",
                "capabilities": [capability],
                "permissions": [permission],
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        with TestClient(app) as client:
            analyst = register_agent(
                client,
                "Phase 9 Sales Analyst",
                "data_analysis",
                "process_data",
            )
            reporter = register_agent(
                client,
                "Phase 9 Report Writer",
                "report_generation",
                "generate_reports",
            )
            csv_data = (
                Path(__file__).parent
                .joinpath("fixtures", "phase9_sales.csv")
                .read_text(encoding="utf-8")
            )
            submitted = client.post(
                "/api/v1/planner/generate-allocate-and-execute",
                json={
                    "objective": (
                        "Analyze CSV sales by product, identify the "
                        "highest-selling product, and generate a report."
                    ),
                    "input_context": {"csv_data": csv_data},
                },
            )

            assert submitted.status_code == 202, submitted.text
            queued = submitted.json()
            assert queued["status"] == "pending"
            assert [step["runtime_operation"] for step in queued["steps"]] == [
                "analyze_csv",
                "generate_report",
            ]
            assert [step["agent_id"] for step in queued["steps"]] == [
                analyst["id"],
                reporter["id"],
            ]

            worker_session = sessionmaker(
                autocommit=False,
                autoflush=False,
                bind=db.get_bind(),
            )()
            try:
                worker = ExecutionService(worker_session)
                assert worker.run_next_pending_execution()
                run = worker.get_execution(queued["id"], owner.id)
                assert run.status is ExecutionStatus.COMPLETED
                analysis, report = run.steps
                assert analysis.output["total"] == "10600"
                assert analysis.output["average"] == "2120"
                assert analysis.output["highest_selling_product"] == {
                    "product": "Laptop",
                    "total": "8000",
                }
                assert report.input_context["dependency_outputs"]["1"] == (
                    analysis.output
                )
                assert (
                    "Highest-selling product: Laptop (8000)"
                    in report.output["report"]
                )
                assert run.task.status is TaskStatus.COMPLETED
            finally:
                worker_session.close()

            for agent in (analyst, reporter):
                reputation = client.get(
                    f"/api/v1/reputation/agents/{agent['id']}"
                )
                assert reputation.status_code == 200
                assert reputation.json()["successful_tasks"] == 1
                assert reputation.json()["trust_score"] == "100.00"
                outcomes = client.get(
                    f"/api/v1/reputation/agents/{agent['id']}/outcomes"
                )
                assert outcomes.status_code == 200
                assert outcomes.json()[0]["succeeded"] is True

            discovered = client.get(
                "/api/v1/agents/discover",
                params={
                    "required_capabilities": "data_analysis",
                    "required_permissions": "process_data",
                },
            )
            assert discovered.status_code == 200
            assert discovered.json()[0]["trust_score"] == 100.0
            events = client.get("/api/v1/security/events")
            assert events.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def test_planner_allocation_then_execution_submission_preserves_task(
    db,
    monkeypatch,
):
    import app.api.v1.endpoints.planner as planner_endpoint

    owner = create_user(db, "allocation_execution_owner")
    agent = create_agent(db, owner.id, "Sales workflow agent")
    task = Task(
        user_id=owner.id,
        title="Analyze sales",
        description="Analyze CSV sales and report the highest-selling product",
        status=TaskStatus.PLANNING,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    plan = ExecutionPlan(
        objective="Analyze CSV sales and report the highest-selling product",
        expected_outcome="Product sales report",
        steps=[
            PlanStep(
                step_number=1,
                description="Analyze product sales",
                required_capabilities=["data_analysis"],
                required_permissions=["process_data"],
                runtime_operation="analyze_csv",
                runtime_parameters={
                    "amount_column": "amount",
                    "group_by_column": "product",
                    "identify_highest_selling_product": True,
                },
                depends_on=[],
            ),
            PlanStep(
                step_number=2,
                description="Generate a product sales report",
                required_capabilities=["report_generation"],
                required_permissions=["generate_reports"],
                runtime_operation="generate_report",
                depends_on=[1],
            ),
        ],
    )

    class StubPlannerService:
        def __init__(self, provider):
            self.provider = provider

        def create_plan(self, objective):
            assert objective == plan.objective
            return plan

    monkeypatch.setattr(
        planner_endpoint,
        "GroqPlannerProvider",
        lambda: object(),
    )
    monkeypatch.setattr(
        planner_endpoint,
        "PlannerService",
        StubPlannerService,
    )

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: owner
    client = TestClient(app)
    try:
        allocation_response = client.post(
            "/api/v1/planner/generate-and-allocate",
            json={"objective": plan.objective},
        )
        assert allocation_response.status_code == 200
        allocation = allocation_response.json()
        assert "task_id" not in allocation
        assert "status" not in allocation
        assert allocation["allocated_steps"] == 2
        assert db.get(Task, task.id).status is TaskStatus.PLANNING
        assert db.query(TaskAssignment).filter_by(
            task_id=task.id
        ).count() == 0

        execution_response = client.post(
            "/api/v1/executions/",
            json={
                "task_id": task.id,
                "allocation": allocation,
                "input_context": {
                    "csv_data": "product,amount\nWidget,10\nGadget,5\n"
                },
            },
        )
        assert execution_response.status_code == 202
        execution = execution_response.json()
        assert execution["task_id"] == task.id
        assert execution["status"] == "pending"
        assert db.get(Task, task.id).status is TaskStatus.PLANNING

        duplicate_response = client.post(
            "/api/v1/executions/",
            json={
                "task_id": task.id,
                "allocation": allocation,
            },
        )
        assert duplicate_response.status_code == 409
        assert "already has an active execution" in (
            duplicate_response.json()["detail"]
        )

        terminal_task = Task(
            user_id=owner.id,
            title="Completed task",
            description="A legitimately completed task",
            status=TaskStatus.COMPLETED,
        )
        db.add(terminal_task)
        db.commit()
        terminal_response = client.post(
            "/api/v1/executions/",
            json={
                "task_id": terminal_task.id,
                "allocation": allocation,
            },
        )
        assert terminal_response.status_code == 409
        assert terminal_response.json()["detail"] == (
            "Cannot execute a plan for a terminal task."
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def test_invalid_dependency_graph_is_rejected():
    with pytest.raises(ValueError, match="contain a cycle"):
        PlanAllocation(
            objective="cycle",
            allocations=[
                StepAllocation(
                    step=PlanStep(
                        step_number=1,
                        description="one",
                        runtime_operation="analyze_csv",
                        depends_on=[2],
                    ),
                    agent_id=1,
                    agent_name="A",
                    allocation_status="allocated",
                ),
                StepAllocation(
                    step=PlanStep(
                        step_number=2,
                        description="two",
                        runtime_operation="analyze_csv",
                        depends_on=[1],
                    ),
                    agent_id=1,
                    agent_name="A",
                    allocation_status="allocated",
                ),
            ],
            total_steps=2,
            allocated_steps=2,
            unallocated_steps=0,
        )


def test_legacy_plan_steps_default_to_sequential_dependencies():
    plan = ExecutionPlan(
        objective="legacy plan",
        steps=[
            {
                "step_number": 1,
                "description": "First",
                "runtime_operation": "analyze_csv",
            },
            {
                "step_number": 2,
                "description": "Second",
                "runtime_operation": "analyze_csv",
            },
            {
                "step_number": 3,
                "description": "Third",
                "runtime_operation": "analyze_csv",
            },
        ],
        expected_outcome="Done",
    )

    assert effective_step_dependencies(plan.steps) == {
        1: [],
        2: [1],
        3: [2],
    }


def test_production_runtime_requires_https_and_api_key():
    base = {
        "db_user": "test_user",
        "db_password": "test_password",
        "secret_key": "test_secret",
        "app_env": "production",
        "debug": False,
        "_env_file": None,
    }

    with pytest.raises(ValueError, match="HTTPS"):
        Settings(
            **base,
            agent_runtime_url="http://runtime.example/v1",
            agent_runtime_api_key="token",
        )

    with pytest.raises(ValueError, match="API_KEY"):
        Settings(
            **base,
            agent_runtime_url="https://runtime.example/v1",
        )
