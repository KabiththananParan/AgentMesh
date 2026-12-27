
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.database import SessionLocal


def test_database_connection():
    print("Creating database session...")

    try:
        with SessionLocal() as session:
            print("Database session created successfully!")

            result = session.execute(
                text("SELECT version();")
            )

            version = result.scalar_one()

            print("PostgreSQL query executed successfully!")
            print(f"PostgreSQL version: {version}")

    except OperationalError as error:
        print("Database connection failed.")
        print("Check your credentials, database configuration, and server status.")
        print(f"Error: {error.orig}")

    except SQLAlchemyError as error:
        print("A SQLAlchemy error occurred.")
        print(f"Error: {error}")

    finally:
        print("Database session closed (or cleanup completed).")


if __name__ == "__main__":
    test_database_connection()
