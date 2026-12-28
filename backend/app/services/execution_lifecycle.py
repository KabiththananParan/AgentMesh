from app.models.execution import (
    ExecutionRun,
    ExecutionStatus,
    ExecutionStep,
    ExecutionStepStatus,
)


EXECUTION_TRANSITIONS = {
    ExecutionStatus.PENDING: {
        ExecutionStatus.RUNNING,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    },
    ExecutionStatus.RUNNING: {
        ExecutionStatus.COMPLETED,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    },
    ExecutionStatus.FAILED: {ExecutionStatus.RUNNING},
    ExecutionStatus.COMPLETED: set(),
    ExecutionStatus.CANCELLED: set(),
}

STEP_TRANSITIONS = {
    ExecutionStepStatus.PENDING: {
        ExecutionStepStatus.RUNNING,
        ExecutionStepStatus.FAILED,
        ExecutionStepStatus.CANCELLED,
    },
    ExecutionStepStatus.RUNNING: {
        ExecutionStepStatus.COMPLETED,
        ExecutionStepStatus.FAILED,
        ExecutionStepStatus.CANCELLED,
    },
    ExecutionStepStatus.FAILED: {ExecutionStepStatus.PENDING},
    ExecutionStepStatus.COMPLETED: set(),
    ExecutionStepStatus.CANCELLED: set(),
}


def transition_execution(
    execution: ExecutionRun,
    new_status: ExecutionStatus,
    *,
    retry: bool = False,
) -> None:
    allowed = EXECUTION_TRANSITIONS[execution.status]
    if new_status not in allowed or (
        execution.status == ExecutionStatus.FAILED
        and new_status == ExecutionStatus.RUNNING
        and not retry
    ):
        raise ValueError(
            f"Invalid execution transition: "
            f"{execution.status.value} -> {new_status.value}"
        )
    execution.status = new_status


def transition_execution_step(
    step: ExecutionStep,
    new_status: ExecutionStepStatus,
    *,
    retry: bool = False,
) -> None:
    allowed = STEP_TRANSITIONS[step.status]
    if new_status not in allowed or (
        step.status == ExecutionStepStatus.FAILED
        and new_status == ExecutionStepStatus.PENDING
        and not retry
    ):
        raise ValueError(
            f"Invalid execution-step transition: "
            f"{step.status.value} -> {new_status.value}"
        )
    step.status = new_status
