
from app.models.task_assignment import AssignmentStatus
from app.services.assignment_lifecycle import validate_assignment_transition


def test_completed_assignment_cannot_restart():
    try:
        validate_assignment_transition(
            current_status=AssignmentStatus.COMPLETED,
            new_status=AssignmentStatus.IN_PROGRESS,
        )

        raise AssertionError(
            "Completed assignment was incorrectly restarted."
        )

    except ValueError as error:
        if "Invalid assignment transition" not in str(error):
            raise

        print("Terminal-state protection passed!")
        print(f"Rejected: {error}")


if __name__ == "__main__":
    test_completed_assignment_cannot_restart()
