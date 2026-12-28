
from app.models.task_assignment import AssignmentStatus
from app.services.assignment_lifecycle import validate_assignment_transition


def test_assigned_to_rejected():
    validate_assignment_transition(
        AssignmentStatus.ASSIGNED,
        AssignmentStatus.REJECTED,
    )
    print("ASSIGNED -> REJECTED: Passed")


def test_accepted_to_failed():
    validate_assignment_transition(
        AssignmentStatus.ACCEPTED,
        AssignmentStatus.FAILED,
    )
    print("ACCEPTED -> FAILED: Passed")


def test_in_progress_to_failed():
    validate_assignment_transition(
        AssignmentStatus.IN_PROGRESS,
        AssignmentStatus.FAILED,
    )
    print("IN_PROGRESS -> FAILED: Passed")


def test_invalid_terminal_transitions():
    invalid_transitions = [
        (AssignmentStatus.REJECTED, AssignmentStatus.IN_PROGRESS),
        (AssignmentStatus.FAILED, AssignmentStatus.ACCEPTED),
        (AssignmentStatus.CANCELLED, AssignmentStatus.COMPLETED),
    ]

    for current_status, new_status in invalid_transitions:
        try:
            validate_assignment_transition(current_status, new_status)
            raise AssertionError(
                f"Invalid transition was allowed: "
                f"{current_status.value} -> {new_status.value}"
            )
        except ValueError:
            print(
                f"{current_status.value} -> {new_status.value}: "
                "Correctly rejected"
            )


if __name__ == "__main__":
    test_assigned_to_rejected()
    test_accepted_to_failed()
    test_in_progress_to_failed()
    test_invalid_terminal_transitions()

    print("\nAll terminal transition tests passed!")
