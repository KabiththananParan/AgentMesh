import argparse
import logging
import time
from uuid import uuid4

from app.database import SessionLocal
from app.services.execution import ExecutionService


logger = logging.getLogger(__name__)


def run_worker(
    *,
    poll_interval: float = 1.0,
    once: bool = False,
) -> None:
    if poll_interval <= 0:
        raise ValueError("poll_interval must be greater than zero.")

    worker_id = uuid4().hex
    while True:
        db = SessionLocal()
        try:
            service = ExecutionService(
                db,
                worker_id=worker_id,
                session_factory=SessionLocal,
            )
            recovered = service.recover_stale_executions(limit=10)
            worked = bool(recovered)
            if not worked:
                worked = service.run_next_pending_execution()
        except Exception as error:
            db.rollback()
            logger.error(
                "Execution worker failed to process a run",
                extra={
                    "event_type": "execution_worker_error",
                    "event_data": {
                        "worker_id": worker_id,
                        "error_type": type(error).__name__,
                    },
                },
            )
            worked = False
        finally:
            db.close()

        if once:
            return
        if not worked:
            time.sleep(poll_interval)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Process durable AgentMesh execution runs."
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="Seconds to wait when no pending executions are available.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process at most one pending execution and exit.",
    )
    args = parser.parse_args()
    run_worker(
        poll_interval=args.poll_interval,
        once=args.once,
    )


if __name__ == "__main__":
    main()
