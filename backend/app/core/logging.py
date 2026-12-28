
import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings


SENSITIVE_FIELDS = {
    "password",
    "secret",
    "secret_key",
    "access_token",
    "refresh_token",
    "private_key",
    "authorization",
    "credentials",
}


def sanitize_event_data(data: Any) -> Any:
    """Remove sensitive fields and sanitize nested event data."""

    if isinstance(data, dict):
        sanitized = {}

        for key, value in data.items():
            normalized_key = str(key).lower().replace("-", "_")

            if (
                normalized_key in SENSITIVE_FIELDS
                or normalized_key.endswith("_password")
                or normalized_key.endswith("_token")
                or normalized_key.endswith("_secret")
                or normalized_key.endswith("_private_key")
            ):
                continue

            sanitized[str(key)] = sanitize_event_data(value)

        return sanitized

    if isinstance(data, (list, tuple, set)):
        return [
            sanitize_event_data(item)
            for item in data
        ]

    if data is None or isinstance(data, (str, int, float, bool)):
        return data

    # Prevent unsupported objects from breaking JSON formatting.
    try:
        json.dumps(data)
        return data
    except (TypeError, ValueError, OverflowError):
        return repr(data)


class JsonFormatter(logging.Formatter):
    """Format log records as structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=timezone.utc,
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if record.exc_info:
            log_data["exception"] = self.formatException(
                record.exc_info
            )

        if hasattr(record, "event_type"):
            log_data["event_type"] = record.event_type

        if hasattr(record, "event_data"):
            log_data["event_data"] = sanitize_event_data(
                record.event_data
            )

        return json.dumps(log_data, default=repr)


class DevelopmentFormatter(logging.Formatter):
    """Format readable console logs for development."""

    def __init__(self):
        super().__init__(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )


def setup_logging(
    environment: str | None = None,
    debug: bool | None = None,
) -> None:
    """Configure centralized application logging."""

    environment = environment or settings.app_env
    debug = settings.debug if debug is None else debug

    root_logger = logging.getLogger()

    # Remove only handlers managed by this module.
    for handler in root_logger.handlers[:]:
        if getattr(handler, "_agentmesh_handler", False):
            root_logger.removeHandler(handler)
            handler.close()

    log_level = logging.DEBUG if debug else logging.INFO
    root_logger.setLevel(log_level)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler._agentmesh_handler = True

    if environment == "production":
        console_handler.setFormatter(JsonFormatter())
    else:
        console_handler.setFormatter(DevelopmentFormatter())

    console_handler.setLevel(log_level)

    root_logger.addHandler(console_handler)

    # Prevent excessively verbose third-party SQL logs.
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.WARNING
    )


def get_logger(name: str) -> logging.Logger:
    """Return a named application logger."""

    return logging.getLogger(name)


class SecurityLogger:
    """Centralized logging for security-related events."""

    def __init__(self):
        self.logger = logging.getLogger("agentmesh.security")

    def _log_event(
        self,
        level: int,
        event_type: str,
        message: str,
        event_data: dict[str, Any] | None = None,
    ) -> None:
        safe_event_data = sanitize_event_data(
            event_data or {}
        )

        self.logger.log(
            level,
            message,
            extra={
                "event_type": event_type,
                "event_data": safe_event_data,
            },
        )

    def agent_impersonation_detected(
        self,
        message: str,
        event_data: dict[str, Any] | None = None,
    ) -> None:
        """Log a suspected or detected impersonation attempt."""

        self._log_event(
            logging.WARNING,
            "agent_impersonation_detected",
            message,
            event_data,
        )

    def agent_impersonation_confirmed(
        self,
        message: str,
        event_data: dict[str, Any] | None = None,
    ) -> None:
        """Log a confirmed agent impersonation incident."""

        self._log_event(
            logging.ERROR,
            "agent_impersonation_confirmed",
            message,
            event_data,
        )

    def agent_impersonation(
        self,
        message: str,
        event_data: dict[str, Any] | None = None,
    ) -> None:
        """Backward-compatible alias for detected impersonation."""

        self.agent_impersonation_detected(
            message,
            event_data,
        )

    def invalid_signature(
        self,
        message: str,
        event_data: dict[str, Any] | None = None,
    ) -> None:
        self._log_event(
            logging.WARNING,
            "invalid_signature",
            message,
            event_data,
        )

    def suspicious_activity(
        self,
        message: str,
        event_data: dict[str, Any] | None = None,
    ) -> None:
        self._log_event(
            logging.WARNING,
            "suspicious_activity",
            message,
            event_data,
        )


# Initialize centralized logging.
setup_logging()

# Shared security logger instance.
security_logger = SecurityLogger()
