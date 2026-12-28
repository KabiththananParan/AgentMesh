
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote_plus

from pydantic import (
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]


class Settings(BaseSettings):

    # Application settings
    app_name: str = "AgentMesh"

    app_env: Literal[
        "development",
        "testing",
        "production",
    ] = "development"

    debug: bool = True

    # Database configuration
    db_host: NonEmptyString = "localhost"
    db_port: int = Field(
        default=5432,
        ge=1,
        le=65535,
    )
    db_name: NonEmptyString = "agentmesh"
    db_user: NonEmptyString
    db_password: SecretStr

    # Security settings
    secret_key: SecretStr

    access_token_expire_minutes: int = Field(
        default=30,
        gt=0,
    )

    # CORS settings
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.app_env == "production" and self.debug:
            raise ValueError(
                "DEBUG must be False when APP_ENV is production."
            )

        return self

    @property
    def database_url(self) -> str:
        encoded_user = quote_plus(self.db_user)
        encoded_password = quote_plus(
            self.db_password.get_secret_value()
        )

        return (
            f"postgresql+psycopg://{encoded_user}:{encoded_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
