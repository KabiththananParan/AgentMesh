
import io
import json
import logging
import unittest

from unittest.mock import patch

from app.core.logging import (
    JsonFormatter,
    DevelopmentFormatter,
    SecurityLogger,
    get_logger,
    setup_logging,
)


class LoggingTests(unittest.TestCase):

    def tearDown(self):
        root_logger = logging.getLogger()

        for handler in root_logger.handlers[:]:
            if getattr(handler, "_agentmesh_handler", False):
                root_logger.removeHandler(handler)
                handler.close()

        setup_logging()

    def test_development_formatting(self):
        stream = io.StringIO()

        with patch("sys.stdout", stream):
            setup_logging(
                environment="development",
                debug=True,
            )

            get_logger("test.development").info(
                "Development test message"
            )

        output = stream.getvalue()

        self.assertIn("INFO", output)
        self.assertIn("test.development", output)
        self.assertIn("Development test message", output)

        self.assertIsInstance(
            logging.getLogger().handlers[-1].formatter,
            DevelopmentFormatter,
        )

    def test_production_json_formatting(self):
        stream = io.StringIO()

        with patch("sys.stdout", stream):
            setup_logging(
                environment="production",
                debug=False,
            )

            get_logger("test.production").info(
                "Production test message"
            )

        output = stream.getvalue()
        log_data = json.loads(output)

        self.assertEqual(
            log_data["level"],
            "INFO",
        )

        self.assertEqual(
            log_data["message"],
            "Production test message",
        )

        self.assertIn("timestamp", log_data)

        self.assertIsInstance(
            logging.getLogger().handlers[-1].formatter,
            JsonFormatter,
        )

    def test_security_event_type(self):
        stream = io.StringIO()

        with patch("sys.stdout", stream):
            setup_logging(
                environment="production",
                debug=True,
            )

            security_logger = SecurityLogger()

            security_logger.invalid_signature(
                "Invalid signature detected",
                {"agent_id": 12},
            )

        log_data = json.loads(stream.getvalue())

        self.assertEqual(
            log_data["event_type"],
            "invalid_signature",
        )

        self.assertEqual(
            log_data["event_data"]["agent_id"],
            12,
        )

    def test_sensitive_event_data_is_filtered(self):
        stream = io.StringIO()

        with patch("sys.stdout", stream):
            setup_logging(
                environment="production",
                debug=True,
            )

            SecurityLogger().suspicious_activity(
                "Suspicious request",
                {
                    "agent_id": 12,
                    "password": "hidden",
                    "access_token": "hidden",
                    "private_key": "hidden",
                },
            )

        log_data = json.loads(stream.getvalue())
        event_data = log_data["event_data"]

        self.assertEqual(event_data["agent_id"], 12)
        self.assertNotIn("password", event_data)
        self.assertNotIn("access_token", event_data)
        self.assertNotIn("private_key", event_data)

    def test_non_serializable_event_data(self):
        stream = io.StringIO()

        with patch("sys.stdout", stream):
            setup_logging(
                environment="production",
                debug=True,
            )

            SecurityLogger().suspicious_activity(
                "Unsupported object test",
                {"object": object()},
            )

        log_data = json.loads(stream.getvalue())

        self.assertIn(
            "object",
            log_data["event_data"],
        )

        self.assertIsInstance(
            log_data["event_data"]["object"],
            str,
        )

    def test_exception_traceback(self):
        stream = io.StringIO()

        with patch("sys.stdout", stream):
            setup_logging(
                environment="production",
                debug=True,
            )

            logger = get_logger("test.exception")

            try:
                raise ValueError("Test exception")
            except ValueError:
                logger.exception("Exception occurred")

        log_data = json.loads(stream.getvalue())

        self.assertIn("exception", log_data)
        self.assertIn(
            "ValueError: Test exception",
            log_data["exception"],
        )

    def test_setup_logging_does_not_duplicate_handlers(self):
        root_logger = logging.getLogger()

        setup_logging(environment="development")
        first_count = sum(
            getattr(handler, "_agentmesh_handler", False)
            for handler in root_logger.handlers
        )

        setup_logging(environment="production")
        second_count = sum(
            getattr(handler, "_agentmesh_handler", False)
            for handler in root_logger.handlers
        )

        self.assertEqual(first_count, 1)
        self.assertEqual(second_count, 1)


if __name__ == "__main__":
    unittest.main()
