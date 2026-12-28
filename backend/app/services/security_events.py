import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models.security_event import SecurityEvent


logger = logging.getLogger(__name__)


def record_security_event(
    db: Session,
    *,
    event_type: str,
    severity: str,
    actor_user_id: int | None,
    agent_id: int | None,
    details: dict[str, Any],
) -> SecurityEvent:
    event = SecurityEvent(
        actor_user_id=actor_user_id,
        agent_id=agent_id,
        event_type=event_type,
        severity=severity,
        details=details,
    )
    db.add(event)
    logger.log(
        logging.WARNING if severity in {"warning", "error"} else logging.INFO,
        "AgentMesh security event",
        extra={
            "event_type": event_type,
            "event_data": {
                "actor_user_id": actor_user_id,
                "agent_id": agent_id,
                "severity": severity,
                "details": details,
            },
        },
    )
    return event
