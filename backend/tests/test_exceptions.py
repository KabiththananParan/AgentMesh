
import unittest

from app.core.exceptions import (
    AgentMeshException,
    AgentNotFoundError,
    AgentAlreadyRegisteredError,
    InvalidAgentIdentityError,
    PermissionDeniedError,
    NoSuitableAgentsFoundError,
    TaskExecutionError,
    InvalidReputationReviewError,
    SecurityVerificationError,
)


class ExceptionHierarchyTests(unittest.TestCase):

    def setUp(self):
        self.exception_classes = [
            AgentNotFoundError,
            AgentAlreadyRegisteredError,
            InvalidAgentIdentityError,
            PermissionDeniedError,
            NoSuitableAgentsFoundError,
            TaskExecutionError,
            InvalidReputationReviewError,
            SecurityVerificationError,
        ]

    def test_specialized_exceptions_inherit_from_base(self):
        for exception_class in self.exception_classes:
            with self.subTest(exception=exception_class.__name__):
                self.assertTrue(
                    issubclass(exception_class, AgentMeshException)
                )

    def test_each_exception_can_be_raised_and_caught(self):
        for exception_class in self.exception_classes:
            with self.subTest(exception=exception_class.__name__):
                with self.assertRaises(exception_class):
                    raise exception_class("Test exception")

    def test_custom_error_messages_are_preserved(self):
        custom_message = "Agent was not found."

        error = AgentNotFoundError(custom_message)

        self.assertEqual(error.message, custom_message)
        self.assertEqual(str(error), custom_message)

    def test_base_exception_default_message(self):
        error = AgentMeshException()

        self.assertEqual(
            error.message,
            "An AgentMesh application error occurred.",
        )
        self.assertEqual(
            str(error),
            "An AgentMesh application error occurred.",
        )


if __name__ == "__main__":
    unittest.main()
