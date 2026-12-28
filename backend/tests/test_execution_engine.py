from datetime import datetime, timedelta, timezone
from threading import Lock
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


class RecordingExecutor:
    def __init__(self, handler=None):
        self.handler = handler
        self.requests = []

    def execute(self, request: AgentExecutionRequest):
        self.requests.append(request)
        if self.handler is not None:
            return self.handler(request)
        return AgentExecutionResult(
            output={"step": request.execution_step_id},
            duration_ms=5,
        )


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
        },
        input_context={
            "csv_data": (
                "product,amount\n"
                "Widget,3000\n"
                "Widget,2500\n"
                "Gadget,2000\n"
                "Gadget,1000\n"
                "Gizmo,2100\n"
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
        "Gadget": "3000",
        "Gizmo": "2100",
        "Widget": "5500",
    }
    assert output["total"] == "10600"
    assert output["average"] == "2120"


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
            "January,Widget,3000\n"
            "January,Widget,2500\n"
            "January,Gadget,2000\n"
            "February,Gadget,1000\n"
            "February,Gizmo,2100\n"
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
        "row_count": 5,
        "columns": ["month", "product", "amount"],
        "amount_column": "amount",
        "group_by_column": "product",
        "total": "10600",
        "average": "2120",
        "group_totals": {
            "Gadget": "3000",
            "Gizmo": "2100",
            "Widget": "5500",
        },
    }
    assert report_result.input_context["dependency_outputs"]["1"] == (
        analysis.output
    )
    assert "Total amount: 10600" in report_result.output["report"]
    assert "Widget: 5500" in report_result.output["report"]
    assert (
        "Highest-selling product: Widget (5500)"
        in report_result.output["report"]
    )
    assert report_result.output["highest_value_group"] == {
        "column": "product",
        "value": "Widget",
        "total": "5500",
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


def test_invalid_dependency_graph_is_rejected():
    with pytest.raises(ValueError, match="contain a cycle"):
        PlanAllocation(
            objective="cycle",
            allocations=[
                StepAllocation(
                    step=PlanStep(
                        step_number=1,
                        description="one",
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
            {"step_number": 1, "description": "First"},
            {"step_number": 2, "description": "Second"},
            {"step_number": 3, "description": "Third"},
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
