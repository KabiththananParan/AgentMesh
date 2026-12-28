
class AgentMeshException(Exception):
    """Base exception for all AgentMesh application errors."""

    def __init__(
        self,
        message: str = "An AgentMesh application error occurred.",
    ):
        self.message = message
        super().__init__(self.message)


# Agent exceptions
class AgentNotFoundError(AgentMeshException):
    """Raised when the requested agent does not exist."""


class AgentAlreadyRegisteredError(AgentMeshException):
    """Raised when an agent is already registered."""


class InvalidAgentIdentityError(AgentMeshException):
    """Raised when an agent's identity cannot be validated."""


# Permission exceptions
class PermissionDeniedError(AgentMeshException):
    """Raised when an operation is not permitted."""


# Agent discovery exceptions
class NoSuitableAgentsFoundError(AgentMeshException):
    """Raised when no agents satisfy the discovery requirements."""


# Task exceptions
class TaskExecutionError(AgentMeshException):
    """Raised when task execution fails."""


# Reputation exceptions
class InvalidReputationReviewError(AgentMeshException):
    """Raised when a reputation review is invalid."""


# Security exceptions
class SecurityVerificationError(AgentMeshException):
    """Raised when a security verification fails."""
