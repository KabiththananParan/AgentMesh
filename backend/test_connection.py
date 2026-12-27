
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.database import engine


def test_database_connection():
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT version();")
            )

            version = result.scalar()

            print("Database connection successful!")
            print(f"PostgreSQL version: {version}")

    except OperationalError as error:
        print("Database connection failed.")
        print("Check your database configuration, credentials, and server status.")
        print(f"Error: {error.orig}")

    except SQLAlchemyError as error:
        print("A SQLAlchemy error occurred.")
        print(f"Error: {error}")


if __name__ == "__main__":
    test_database_connection()
