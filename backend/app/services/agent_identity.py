import base64
import binascii
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey,
)
from sqlalchemy.orm import Session

from app.models.agent import Agent, AgentStatus
from app.schemas.security import (
    IdentityChallengeResponse,
    IdentityVerificationResponse,
)
from app.services.security_events import record_security_event


CHALLENGE_TTL = timedelta(minutes=5)


class AgentIdentityNotFoundError(LookupError):
    pass


class AgentIdentityVerificationError(ValueError):
    pass


class AgentIdentityConflictError(ValueError):
    pass


def identity_signing_message(agent_id: int, challenge: str) -> bytes:
    return (
        f"agentmesh-agent-identity-v1:{agent_id}:{challenge}"
    ).encode("utf-8")


def agent_identity_integrity_is_valid(agent: Agent) -> bool:
    identity_fields = (
        agent.identity_public_key,
        agent.identity_fingerprint,
        agent.identity_verified_at,
    )
    if all(value is None for value in identity_fields):
        return True
    return agent.identity_verified


def issue_identity_challenge(
    db: Session,
    *,
    agent_id: int,
    owner_id: int,
) -> IdentityChallengeResponse:
    agent = (
        db.query(Agent)
        .filter(Agent.id == agent_id)
        .with_for_update()
        .first()
    )
    if (
        agent is None
        or agent.owner_id != owner_id
        or agent.status == AgentStatus.DELETED
    ):
        record_security_event(
            db,
            event_type="agent_identity_challenge_denied",
            severity="warning",
            actor_user_id=owner_id,
            agent_id=agent.id if agent is not None else None,
            details={
                "attempted_agent_id": agent_id,
                "reason": "not_found_or_not_owned",
            },
        )
        db.commit()
        raise AgentIdentityNotFoundError("Agent not found.")

    challenge = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + CHALLENGE_TTL
    agent.identity_challenge_hash = hashlib.sha256(
        challenge.encode("utf-8")
    ).hexdigest()
    agent.identity_challenge_expires_at = expires_at
    record_security_event(
        db,
        event_type="agent_identity_challenge_issued",
        severity="info",
        actor_user_id=owner_id,
        agent_id=agent.id,
        details={"expires_at": expires_at.isoformat()},
    )
    db.commit()
    return IdentityChallengeResponse(
        agent_id=agent.id,
        challenge=challenge,
        message=identity_signing_message(agent.id, challenge).decode("utf-8"),
        expires_at=expires_at,
        identity_fingerprint=agent.identity_fingerprint,
    )


def verify_agent_identity(
    db: Session,
    *,
    agent_id: int,
    owner_id: int,
    challenge: str,
    public_key_base64: str,
    signature_base64: str,
) -> IdentityVerificationResponse:
    agent = (
        db.query(Agent)
        .filter(Agent.id == agent_id)
        .with_for_update()
        .first()
    )
    if (
        agent is None
        or agent.owner_id != owner_id
        or agent.status == AgentStatus.DELETED
    ):
        record_security_event(
            db,
            event_type="agent_identity_verification_denied",
            severity="warning",
            actor_user_id=owner_id,
            agent_id=agent.id if agent is not None else None,
            details={
                "attempted_agent_id": agent_id,
                "reason": "not_found_or_not_owned",
            },
        )
        db.commit()
        raise AgentIdentityNotFoundError("Agent not found.")

    now = datetime.now(timezone.utc)
    supplied_challenge_hash = hashlib.sha256(
        challenge.encode("utf-8")
    ).hexdigest()
    challenge_valid = (
        agent.identity_challenge_hash is not None
        and hmac.compare_digest(
            agent.identity_challenge_hash,
            supplied_challenge_hash,
        )
        and agent.identity_challenge_expires_at is not None
        and _as_utc(agent.identity_challenge_expires_at) > now
    )

    try:
        public_key_bytes = base64.b64decode(
            public_key_base64,
            validate=True,
        )
        signature = base64.b64decode(
            signature_base64,
            validate=True,
        )
        if len(public_key_bytes) != 32 or len(signature) != 64:
            raise ValueError("Invalid Ed25519 key or signature size.")
        public_key = Ed25519PublicKey.from_public_bytes(public_key_bytes)
        public_key.verify(
            signature,
            identity_signing_message(agent_id, challenge),
        )
    except (binascii.Error, InvalidSignature, ValueError):
        challenge_valid = False
        public_key_bytes = b""

    reason: str | None = None
    if not challenge_valid:
        reason = "invalid_or_expired_proof"
    elif not agent_identity_integrity_is_valid(agent):
        reason = "stored_identity_integrity_failure"
    elif (
        agent.identity_public_key is not None
        and not hmac.compare_digest(
            base64.b64decode(agent.identity_public_key),
            public_key_bytes,
        )
    ):
        reason = "identity_key_rotation_not_supported"

    agent.identity_challenge_hash = None
    agent.identity_challenge_expires_at = None
    if reason is not None:
        record_security_event(
            db,
            event_type="agent_identity_verification_failed",
            severity="warning",
            actor_user_id=owner_id,
            agent_id=agent.id,
            details={"reason": reason},
        )
        db.commit()
        if reason == "identity_key_rotation_not_supported":
            raise AgentIdentityConflictError(
                "The registered identity key is immutable."
            )
        raise AgentIdentityVerificationError(
            "The agent identity proof is invalid or expired."
        )

    fingerprint = hashlib.sha256(public_key_bytes).hexdigest()
    agent.identity_public_key = base64.b64encode(
        public_key_bytes
    ).decode("ascii")
    agent.identity_fingerprint = fingerprint
    agent.identity_verified_at = now
    record_security_event(
        db,
        event_type="agent_identity_verified",
        severity="info",
        actor_user_id=owner_id,
        agent_id=agent.id,
        details={"identity_fingerprint": fingerprint},
    )
    db.commit()
    return IdentityVerificationResponse(
        agent_id=agent.id,
        identity_fingerprint=fingerprint,
        verified_at=now,
    )


def _as_utc(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )
