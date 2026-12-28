
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote_plus, urlsplit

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
    agent_runtime_provider: Literal["local", "http"] = "local"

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

    # Optional external agent runtime. When unset, execution fails closed.
    agent_runtime_url: str | None = None
    agent_runtime_api_key: SecretStr | None = None
    agent_runtime_timeout_seconds: float = Field(
        default=60,
        gt=0,
        le=600,
    )
    agent_runtime_idempotent_operations: set[str] = Field(
        default_factory=set,
    )
    agent_execution_lease_seconds: int = Field(
        default=30,
        ge=3,
        le=3600,
    )
    agent_execution_max_parallel_steps: int = Field(
        default=4,
        ge=1,
        le=32,
    )
    agent_execution_max_attempts: int = Field(
        default=1,
        ge=1,
        le=5,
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

    @model_validator(mode="after")
    def validate_agent_runtime_settings(self):
        if self.agent_runtime_api_key and not self.agent_runtime_url:
            raise ValueError(
                "AGENT_RUNTIME_URL is required when an API key is configured."
            )

        if self.agent_runtime_url:
            parsed_url = urlsplit(self.agent_runtime_url)
            if (
                parsed_url.scheme not in {"http", "https"}
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
                or parsed_url.query
                or parsed_url.fragment
            ):
                raise ValueError(
                    "AGENT_RUNTIME_URL must be an HTTP(S) URL without "
                    "credentials, query parameters, or a fragment."
                )
            if (
                self.app_env == "production"
                and parsed_url.scheme != "https"
            ):
                raise ValueError(
                    "AGENT_RUNTIME_URL must use HTTPS in production."
                )
            if (
                self.app_env == "production"
                and not self.agent_runtime_api_key
            ):
                raise ValueError(
                    "AGENT_RUNTIME_API_KEY is required in production."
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
