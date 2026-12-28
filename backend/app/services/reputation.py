import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from collections.abc import Sequence

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.agent_outcome import AgentOutcome
from app.models.agent_reputation import AgentReputation
from app.models.execution import ExecutionStep


def evidence_digest(
    execution_id: int,
    assignment_id: int,
    steps: Sequence[ExecutionStep],
) -> str:
    evidence = {
        "execution_id": execution_id,
        "task_assignment_id": assignment_id,
        "steps": [
            {
                "step_number": step.step_number,
                "status": step.status.value,
                "attempt_count": step.attempt_count,
                "output": step.output,
                "error_details": step.error_details,
            }
            for step in sorted(steps, key=lambda item: item.step_number)
        ],
    }
    canonical = json.dumps(
        evidence,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def refresh_agent_reputation(
    db: Session,
    agent_id: int,
) -> AgentReputation:
    successful_tasks = (
        db.query(func.count(AgentOutcome.id))
        .filter(
            AgentOutcome.agent_id == agent_id,
            AgentOutcome.succeeded.is_(True),
        )
        .scalar()
        or 0
    )
    failed_tasks = (
        db.query(func.count(AgentOutcome.id))
        .filter(
            AgentOutcome.agent_id == agent_id,
            AgentOutcome.succeeded.is_(False),
        )
        .scalar()
        or 0
    )
    total_outcomes = successful_tasks + failed_tasks
    score = (
        (
            Decimal(successful_tasks)
            * Decimal("100")
            / Decimal(total_outcomes)
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if total_outcomes
        else Decimal("0.00")
    )

    reputation = (
        db.query(AgentReputation)
        .filter(AgentReputation.agent_id == agent_id)
        .with_for_update()
        .first()
    )
    if reputation is None:
        reputation = AgentReputation(agent_id=agent_id)
        db.add(reputation)
    reputation.successful_tasks = successful_tasks
    reputation.failed_tasks = failed_tasks
    reputation.trust_score = score
    return reputation
