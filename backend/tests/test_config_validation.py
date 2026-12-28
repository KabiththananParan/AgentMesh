
from pydantic import ValidationError

from app.core.config import Settings


BASE_CONFIG = {
    "db_user": "test_user",
    "db_password": "test_password",
    "secret_key": "test_secret",
}


def run_test(name, overrides, should_pass):
    try:
        Settings(
            _env_file=None,
            **BASE_CONFIG,
            **overrides,
        )

        if should_pass:
            print(f"PASS: {name}")
        else:
            print(f"FAIL: {name} - Expected validation error")

    except ValidationError:
        if should_pass:
            print(f"FAIL: {name} - Unexpected validation error")
        else:
            print(f"PASS: {name}")


if __name__ == "__main__":

    run_test(
        "Development with debug enabled",
        {
            "app_env": "development",
            "debug": True,
        },
        True,
    )

    run_test(
        "Production with debug disabled",
        {
            "app_env": "production",
            "debug": False,
        },
        True,
    )

    run_test(
        "Production with debug enabled",
        {
            "app_env": "production",
            "debug": True,
        },
        False,
    )

    run_test(
        "Invalid database port",
        {
            "db_port": 70000,
        },
        False,
    )

    run_test(
        "Zero token expiration",
        {
            "access_token_expire_minutes": 0,
        },
        False,
    )
