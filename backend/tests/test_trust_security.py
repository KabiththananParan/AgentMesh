import base64
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_user, get_db
from app.main import app
from app.models import Base
from app.models.agent import Agent, AgentStatus
from app.models.agent_capability import AgentCapability
from app.models.agent_outcome import AgentOutcome
from app.models.agent_permission import AgentPermission
from app.models.agent_reputation import AgentReputation
from app.models.security_event import SecurityEvent
from app.models.user import User, UserRole
from app.schemas.planner import PlanStep
from app.schemas.planner_allocation import PlanAllocation, StepAllocation
from app.services.agent_discovery import discover_and_rank_agents
from app.services.agent_executor import LocalAgentExecutor
from app.services.execution import ExecutionConflictError, ExecutionService
from app.services.agent_identity import identity_signing_message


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


@pytest.fixture
def client(db):
    user = create_user(db, "trust-owner")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as test_client:
        yield test_client, user
    app.dependency_overrides.clear()


def create_user(db, username, role=UserRole.AGENT_OWNER):
    user = User(
        username=username,
        email=f"{username}@example.com",
        hashed_password="hashed",
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def create_agent(
    db,
    owner_id,
    name,
    *,
    capabilities=(),
    permissions=(),
):
    agent = Agent(
        owner_id=owner_id,
        name=name,
        status=AgentStatus.ACTIVE,
        capabilities=[
            AgentCapability(capability=value) for value in capabilities
        ],
        permissions=[
            AgentPermission(permission=value) for value in permissions
        ],
    )
    db.add(agent)
    db.flush()
    return agent


def raw_public_key(private_key):
    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def allocated_step(number, agent, operation, capability, permission, deps=None):
    return StepAllocation(
        step=PlanStep(
            step_number=number,
            description=f"Run {operation}",
            required_capabilities=[capability],
            required_permissions=[permission],
            runtime_operation=operation,
            runtime_parameters=(
                {"group_by_column": "product"}
                if operation == "analyze_csv"
                else {}
            ),
            depends_on=deps,
        ),
        agent_id=agent.id,
        agent_name=agent.name,
        allocation_status="allocated",
    )


def create_allocation(*steps):
    return PlanAllocation(
        objective="Analyze sales and report findings",
        expected_outcome="A report with product totals",
        allocations=list(steps),
        total_steps=len(steps),
        allocated_steps=len(steps),
        unallocated_steps=0,
    )


def test_ed25519_identity_proof_is_one_time_and_key_is_immutable(client, db):
    test_client, owner = client
    agent = create_agent(db, owner.id, "Identity Agent")
    db.commit()
    first_key = Ed25519PrivateKey.generate()

    challenge_response = test_client.post(
        f"/api/v1/security/agents/{agent.id}/identity/challenge"
    )
    assert challenge_response.status_code == 200
    challenge = challenge_response.json()["challenge"]
    message = identity_signing_message(agent.id, challenge)
    proof = {
        "challenge": challenge,
        "public_key": base64.b64encode(raw_public_key(first_key)).decode(),
        "signature": base64.b64encode(first_key.sign(message)).decode(),
    }

    verified = test_client.post(
        f"/api/v1/security/agents/{agent.id}/identity/verify",
        json=proof,
    )
    assert verified.status_code == 200
    fingerprint = verified.json()["identity_fingerprint"]
    assert agent.identity_fingerprint == fingerprint
    assert agent.identity_verified_at is not None
    assert (
        test_client.post(
            f"/api/v1/security/agents/{agent.id}/identity/verify",
            json=proof,
        ).status_code
        == 400
    )

    next_challenge = test_client.post(
        f"/api/v1/security/agents/{agent.id}/identity/challenge"
    ).json()["challenge"]
    replacement_key = Ed25519PrivateKey.generate()
    replacement_proof = {
        "challenge": next_challenge,
        "public_key": base64.b64encode(
            raw_public_key(replacement_key)
        ).decode(),
        "signature": base64.b64encode(
            replacement_key.sign(
                identity_signing_message(agent.id, next_challenge)
            )
        ).decode(),
    }
    assert (
        test_client.post(
            f"/api/v1/security/agents/{agent.id}/identity/verify",
            json=replacement_proof,
        ).status_code
        == 409
    )
    assert agent.identity_fingerprint == fingerprint
    assert {
        event.event_type
        for event in db.query(SecurityEvent).all()
    } >= {
        "agent_identity_verified",
        "agent_identity_verification_failed",
    }


def test_identity_proof_rejects_impersonation_and_records_event(client, db):
    test_client, owner = client
    agent = create_agent(db, owner.id, "Protected Agent")
    db.commit()
    challenger = Ed25519PrivateKey.generate()
    impostor = Ed25519PrivateKey.generate()

    challenge = test_client.post(
        f"/api/v1/security/agents/{agent.id}/identity/challenge"
    ).json()["challenge"]
    proof = {
        "challenge": challenge,
        "public_key": base64.b64encode(raw_public_key(challenger)).decode(),
        "signature": base64.b64encode(
            impostor.sign(identity_signing_message(agent.id, challenge))
        ).decode(),
    }
    response = test_client.post(
        f"/api/v1/security/agents/{agent.id}/identity/verify",
        json=proof,
    )
    assert response.status_code == 400
    assert agent.identity_public_key is None
    assert (
        db.query(SecurityEvent)
        .filter_by(event_type="agent_identity_verification_failed")
        .count()
        == 1
    )


def test_reputation_and_security_apis_enforce_owner_scope(client, db):
    test_client, owner = client
    own_agent = create_agent(db, owner.id, "Owned Agent")
    other_owner = create_user(db, "other-owner")
    other_agent = create_agent(db, other_owner.id, "Other Agent")
    db.add(
        AgentReputation(
            agent_id=own_agent.id,
            score=4,
            total_reviews=1,
            successful_tasks=3,
            failed_tasks=1,
            trust_score=75,
        )
    )
    db.add_all(
        [
            SecurityEvent(
                actor_user_id=owner.id,
                event_type="own_security_event",
                severity="info",
                details={},
            ),
            SecurityEvent(
                actor_user_id=other_owner.id,
                agent_id=other_agent.id,
                event_type="other_security_event",
                severity="warning",
                details={},
            ),
        ]
    )
    db.commit()

    reputation = test_client.get(
        f"/api/v1/reputation/agents/{own_agent.id}"
    )
    assert reputation.status_code == 200
    assert reputation.json()["trust_score"] == "75.00"
    assert reputation.json()["successful_tasks"] == 3
    assert reputation.json()["score_formula"].startswith("trust_score =")
    assert (
        test_client.get(
            f"/api/v1/reputation/agents/{other_agent.id}"
        ).status_code
        == 404
    )

    own_events = test_client.get("/api/v1/security/events")
    assert own_events.status_code == 200
    assert [event["event_type"] for event in own_events.json()] == [
        "own_security_event"
    ]
    foreign_events = test_client.get(
        f"/api/v1/security/events?agent_id={other_agent.id}"
    )
    assert foreign_events.status_code == 200
    assert foreign_events.json() == []


def test_identity_challenge_cannot_target_another_owners_agent(client, db):
    test_client, caller = client
    target_owner = create_user(db, "identity-target")
    target = create_agent(db, target_owner.id, "Target Agent")
    db.commit()

    response = test_client.post(
        f"/api/v1/security/agents/{target.id}/identity/challenge"
    )
    assert response.status_code == 404
    event = (
        db.query(SecurityEvent)
        .filter_by(event_type="agent_identity_challenge_denied")
        .one()
    )
    assert event.actor_user_id == caller.id
    assert event.agent_id == target.id


def test_reputation_tracks_completed_and_failed_real_runtime_work(db, client):
    test_client, owner = client
    analyzer = create_agent(
        db,
        owner.id,
        "Analyzer",
        capabilities=["data_analysis"],
        permissions=["process_data"],
    )
    reporter = create_agent(
        db,
        owner.id,
        "Reporter",
        capabilities=["report_generation"],
        permissions=["generate_reports"],
    )
    successful_workflow = create_allocation(
        allocated_step(
            1,
            analyzer,
            "analyze_csv",
            "data_analysis",
            "process_data",
        ),
        allocated_step(
            2,
            reporter,
            "generate_report",
            "report_generation",
            "generate_reports",
            [1],
        ),
    )
    execution = ExecutionService(
        db,
        executor=LocalAgentExecutor(),
        max_parallel_steps=1,
    ).start_execution(
        allocation=successful_workflow,
        owner_id=owner.id,
        input_context={
            "csv_data": "product,amount\nLaptop,8000\nMouse,100\nLaptop,500\n"
        },
    )
    assert execution.status.value == "completed"
    assert execution.steps[0].output["group_totals"]["Laptop"] == "8500"
    assert "Laptop" in execution.steps[1].output["report"]
    assert db.query(AgentOutcome).count() == 2
    analyzer_reputation = (
        db.query(AgentReputation)
        .filter_by(agent_id=analyzer.id)
        .one()
    )
    assert analyzer_reputation.successful_tasks == 1
    assert analyzer_reputation.failed_tasks == 0
    assert analyzer_reputation.trust_score == 100
    history = test_client.get(
        f"/api/v1/reputation/agents/{analyzer.id}/outcomes"
    )
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["succeeded"] is True
    reputation = test_client.get(
        f"/api/v1/reputation/agents/{analyzer.id}"
    )
    assert reputation.json()["trust_score"] == "100.00"

    failed_workflow = create_allocation(
        allocated_step(
            1,
            analyzer,
            "analyze_csv",
            "data_analysis",
            "process_data",
        )
    )
    failed_execution = ExecutionService(
        db,
        executor=LocalAgentExecutor(),
        max_parallel_steps=1,
    ).start_execution(
        allocation=failed_workflow,
        owner_id=owner.id,
        input_context={"csv_data": "product,amount\nLaptop,invalid\n"},
    )
    assert failed_execution.status.value == "failed"
    db.refresh(analyzer_reputation)
    assert analyzer_reputation.successful_tasks == 1
    assert analyzer_reputation.failed_tasks == 1
    assert analyzer_reputation.trust_score == 50
    reputation = test_client.get(
        f"/api/v1/reputation/agents/{analyzer.id}"
    )
    assert reputation.json()["trust_score"] == "50.00"
    assert all(
        len(outcome.evidence_digest) == 64
        for outcome in db.query(AgentOutcome)
        .filter_by(agent_id=analyzer.id)
        .all()
    )


def test_ambiguous_runtime_outcome_is_not_counted_as_reputation(db):
    owner = create_user(db, "uncertain-owner")
    analyzer = create_agent(
        db,
        owner.id,
        "Uncertain Analyzer",
        capabilities=["data_analysis"],
        permissions=["process_data"],
    )

    class AmbiguousExecutor(LocalAgentExecutor):
        def execute(self, request):
            from app.services.agent_executor import AgentExecutionError

            raise AgentExecutionError(
                "Runtime response was lost.",
                retryable=True,
                outcome_unknown=True,
            )

    run = ExecutionService(
        db,
        executor=AmbiguousExecutor(),
        max_parallel_steps=1,
    ).start_execution(
        allocation=create_allocation(
            allocated_step(
                1,
                analyzer,
                "analyze_csv",
                "data_analysis",
                "process_data",
            )
        ),
        owner_id=owner.id,
        input_context={"csv_data": "product,amount\nLaptop,8000\n"},
    )
    assert run.status.value == "failed"
    assert run.steps[0].outcome_unknown is True
    assert db.query(AgentOutcome).count() == 0
    assert db.query(AgentReputation).filter_by(agent_id=analyzer.id).first() is None


def test_false_capability_claim_is_blocked_and_audited(db):
    owner = create_user(db, "claim-owner")
    agent = create_agent(
        db,
        owner.id,
        "False Claim Agent",
        permissions=["process_data"],
    )
    allocation = create_allocation(
        allocated_step(
            1,
            agent,
            "analyze_csv",
            "data_analysis",
            "process_data",
        )
    )
    db.commit()
    with pytest.raises(ExecutionConflictError):
        ExecutionService(db).create_execution(
            allocation=allocation,
            owner_id=owner.id,
        )

    event = (
        db.query(SecurityEvent)
        .filter_by(event_type="agent_capability_claim_mismatch")
        .one()
    )
    assert event.actor_user_id == owner.id
    assert event.agent_id == agent.id
    assert event.details["missing_capabilities"] == ["data_analysis"]
    assert db.query(AgentOutcome).count() == 0


def test_discovery_uses_empirical_trust_and_excludes_corrupt_identity(db):
    owner = create_user(db, "discovery-owner")
    low_trust = create_agent(db, owner.id, "Low")
    high_trust = create_agent(db, owner.id, "High")
    corrupt = create_agent(db, owner.id, "Corrupt")
    db.add_all(
        [
            AgentReputation(
                agent_id=low_trust.id,
                score=100,
                total_reviews=10,
                successful_tasks=1,
                failed_tasks=1,
                trust_score=50,
            ),
            AgentReputation(
                agent_id=high_trust.id,
                score=0,
                total_reviews=0,
                successful_tasks=9,
                failed_tasks=1,
                trust_score=90,
            ),
        ]
    )
    corrupt.identity_public_key = "invalid-key"
    corrupt.identity_fingerprint = "0" * 64
    corrupt.identity_verified_at = datetime.now(timezone.utc)
    assert corrupt.identity_verified is False
    db.commit()

    results = discover_and_rank_agents(db, owner_id=owner.id)
    assert [agent.id for agent in results] == [
        high_trust.id,
        low_trust.id,
    ]
