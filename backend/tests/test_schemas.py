
import pytest
from pydantic import ValidationError

from decimal import Decimal

from app.schemas import (
    UserCreate,
    AgentCreate,
    TaskCreate,
    ReputationReviewCreate,
    AgentReputationResponse,
    TokenResponse,
    TokenData,
)

from app.models.user import UserRole
# UserCreate tests

def test_user_create_accepts_valid_input():
    user = UserCreate(
        username="paran",
        email="paran@example.com",
        password="securepassword123",
    )

    assert user.username == "paran"
    assert user.email == "paran@example.com"
    assert user.password == "securepassword123"


def test_user_create_rejects_short_username():
    with pytest.raises(ValidationError):
        UserCreate(
            username="ab",
            email="paran@example.com",
            password="securepassword123",
        )


def test_user_create_rejects_invalid_email():
    with pytest.raises(ValidationError):
        UserCreate(
            username="paran",
            email="invalid-email",
            password="securepassword123",
        )


def test_user_create_rejects_short_password():
    with pytest.raises(ValidationError):
        UserCreate(
            username="paran",
            email="paran@example.com",
            password="short",
        )


def test_user_create_rejects_long_password():
    with pytest.raises(ValidationError):
        UserCreate(
            username="paran",
            email="paran@example.com",
            password="p" * 129,
        )


# AgentCreate tests

def test_agent_create_accepts_valid_input():
    agent = AgentCreate(
        name="Research Assistant",
        description="An AI research agent",
        capabilities=["research", "summarization"],
        permissions=["read", "write"],
    )

    assert agent.name == "Research Assistant"
    assert agent.description == "An AI research agent"
    assert agent.capabilities == ["research", "summarization"]
    assert agent.permissions == ["read", "write"]


def test_agent_create_rejects_short_name():
    with pytest.raises(ValidationError):
        AgentCreate(name="AI")


def test_agent_create_rejects_long_name():
    with pytest.raises(ValidationError):
        AgentCreate(name="A" * 101)


def test_agent_create_defaults_capabilities_to_independent_lists():
    first_agent = AgentCreate(name="First Agent")
    second_agent = AgentCreate(name="Second Agent")

    assert first_agent.capabilities == []
    assert second_agent.capabilities == []

    first_agent.capabilities.append("research")

    assert second_agent.capabilities == []


def test_agent_create_defaults_permissions_to_independent_lists():
    first_agent = AgentCreate(name="First Agent")
    second_agent = AgentCreate(name="Second Agent")

    assert first_agent.permissions == []
    assert second_agent.permissions == []

    first_agent.permissions.append("read")

    assert second_agent.permissions == []
    
    

# TaskCreate tests

def test_task_create_accepts_valid_input():
    task = TaskCreate(
        title="Build an AI research agent",
        description="Create an agent capable of researching technical topics.",
    )

    assert task.title == "Build an AI research agent"
    assert task.description == "Create an agent capable of researching technical topics."


def test_task_create_rejects_empty_title():
    with pytest.raises(ValidationError):
        TaskCreate(
            title="",
            description="A valid task description.",
        )


def test_task_create_rejects_long_title():
    with pytest.raises(ValidationError):
        TaskCreate(
            title="T" * 256,
            description="A valid task description.",
        )


def test_task_create_rejects_missing_description():
    with pytest.raises(ValidationError):
        TaskCreate(
            title="Build an AI agent",
        )




# ReputationReviewCreate tests

def test_reputation_review_create_accepts_comment():
    review = ReputationReviewCreate(
        agent_id=1,
        task_id=10,
        rating=5,
        comment="Excellent work!",
    )

    assert review.agent_id == 1
    assert review.task_id == 10
    assert review.rating == 5
    assert review.comment == "Excellent work!"


def test_reputation_review_create_accepts_without_comment():
    review = ReputationReviewCreate(
        agent_id=1,
        task_id=10,
        rating=4,
    )

    assert review.comment is None


def test_reputation_review_create_rejects_rating_zero():
    with pytest.raises(ValidationError):
        ReputationReviewCreate(
            agent_id=1,
            task_id=10,
            rating=0,
        )


def test_reputation_review_create_rejects_rating_six():
    with pytest.raises(ValidationError):
        ReputationReviewCreate(
            agent_id=1,
            task_id=10,
            rating=6,
        )


def test_reputation_review_create_rejects_missing_agent_id():
    with pytest.raises(ValidationError):
        ReputationReviewCreate(
            task_id=10,
            rating=5,
        )


def test_reputation_review_create_rejects_missing_task_id():
    with pytest.raises(ValidationError):
        ReputationReviewCreate(
            agent_id=1,
            rating=5,
        )



# AgentReputationResponse tests

def test_agent_reputation_response_accepts_valid_data():
    reputation = AgentReputationResponse(
        agent_id=1,
        score=Decimal("85.50"),
        total_reviews=10,
        successful_tasks=15,
        failed_tasks=2,
    )

    assert reputation.agent_id == 1
    assert reputation.score == Decimal("85.50")
    assert reputation.total_reviews == 10
    assert reputation.successful_tasks == 15
    assert reputation.failed_tasks == 2


def test_agent_reputation_response_rejects_score_below_zero():
    with pytest.raises(ValidationError):
        AgentReputationResponse(
            agent_id=1,
            score=Decimal("-0.01"),
            total_reviews=10,
            successful_tasks=15,
            failed_tasks=2,
        )


def test_agent_reputation_response_rejects_score_above_100():
    with pytest.raises(ValidationError):
        AgentReputationResponse(
            agent_id=1,
            score=Decimal("100.01"),
            total_reviews=10,
            successful_tasks=15,
            failed_tasks=2,
        )


def test_agent_reputation_response_rejects_negative_total_reviews():
    with pytest.raises(ValidationError):
        AgentReputationResponse(
            agent_id=1,
            score=Decimal("85.50"),
            total_reviews=-1,
            successful_tasks=15,
            failed_tasks=2,
        )


def test_agent_reputation_response_rejects_negative_successful_tasks():
    with pytest.raises(ValidationError):
        AgentReputationResponse(
            agent_id=1,
            score=Decimal("85.50"),
            total_reviews=10,
            successful_tasks=-1,
            failed_tasks=2,
        )


def test_agent_reputation_response_rejects_negative_failed_tasks():
    with pytest.raises(ValidationError):
        AgentReputationResponse(
            agent_id=1,
            score=Decimal("85.50"),
            total_reviews=10,
            successful_tasks=15,
            failed_tasks=-1,
        )



# TokenResponse tests

def test_token_response_accepts_valid_input():
    token = TokenResponse(
        access_token="example.access.token",
        token_type="bearer",
    )

    assert token.access_token == "example.access.token"
    assert token.token_type == "bearer"


def test_token_response_defaults_token_type_to_bearer():
    token = TokenResponse(
        access_token="example.access.token",
    )

    assert token.token_type == "bearer"


# TokenData tests

def test_token_data_accepts_user_role():
    token_data = TokenData(
        user_id=1,
        role=UserRole.USER,
    )

    assert token_data.user_id == 1
    assert token_data.role == UserRole.USER


def test_token_data_accepts_admin_role():
    token_data = TokenData(
        user_id=2,
        role=UserRole.ADMIN,
    )

    assert token_data.user_id == 2
    assert token_data.role == UserRole.ADMIN


def test_token_data_rejects_missing_user_id():
    with pytest.raises(ValidationError):
        TokenData(
            role=UserRole.USER,
        )


def test_token_data_rejects_invalid_role():
    with pytest.raises(ValidationError):
        TokenData(
            user_id=1,
            role="SUPERUSER",
        )


