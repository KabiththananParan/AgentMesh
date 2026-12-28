
import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from app.api.dependencies import get_db


class DatabaseDependencyTests(unittest.TestCase):

    @patch("app.api.dependencies.SessionLocal")
    def test_get_db_yields_valid_session(self, mock_session_local):
        mock_session = MagicMock(spec=Session)
        mock_session_local.return_value = mock_session

        db_generator = get_db()
        db = next(db_generator)

        self.assertIs(db, mock_session)
        mock_session_local.assert_called_once_with()

        db_generator.close()

    @patch("app.api.dependencies.SessionLocal")
    def test_session_closes_after_generator_finishes(
        self,
        mock_session_local,
    ):
        mock_session = MagicMock(spec=Session)
        mock_session_local.return_value = mock_session

        db_generator = get_db()

        next(db_generator)
        db_generator.close()

        mock_session.close.assert_called_once()

    @patch("app.api.dependencies.SessionLocal")
    def test_session_closes_when_exception_occurs(
        self,
        mock_session_local,
    ):
        mock_session = MagicMock(spec=Session)
        mock_session_local.return_value = mock_session

        db_generator = get_db()

        next(db_generator)

        with self.assertRaises(RuntimeError):
            db_generator.throw(
                RuntimeError("Simulated database operation failure")
            )

        mock_session.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
