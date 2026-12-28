import pytest

from app.models.execution import (
    ExecutionRun,
    ExecutionStatus,
    ExecutionStep,
    ExecutionStepStatus,
)
from app.services.execution_lifecycle import (
    transition_execution,
    transition_execution_step,
)


def test_execution_rejects_terminal_state_changes():
    run = ExecutionRun(status=ExecutionStatus.COMPLETED)

    with pytest.raises(ValueError, match="completed -> running"):
        transition_execution(run, ExecutionStatus.RUNNING)


def test_execution_retry_requires_explicit_recovery():
    run = ExecutionRun(status=ExecutionStatus.FAILED)

    with pytest.raises(ValueError, match="failed -> running"):
        transition_execution(run, ExecutionStatus.RUNNING)

    transition_execution(
        run,
        ExecutionStatus.RUNNING,
        retry=True,
    )
    assert run.status is ExecutionStatus.RUNNING


def test_step_retry_requires_explicit_recovery():
    step = ExecutionStep(status=ExecutionStepStatus.FAILED)

    with pytest.raises(ValueError, match="failed -> pending"):
        transition_execution_step(step, ExecutionStepStatus.PENDING)

    transition_execution_step(
        step,
        ExecutionStepStatus.PENDING,
        retry=True,
    )
    assert step.status is ExecutionStepStatus.PENDING
