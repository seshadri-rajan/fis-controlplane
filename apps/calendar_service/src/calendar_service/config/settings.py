"""Environment-backed settings via pydantic-settings. See .env.example."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CALENDAR_", env_file=".env", extra="ignore")

    log_level: str = "INFO"
    db_backend: Literal["sqlite", "postgresql"]
    db_name: str = Field(min_length=1)
    db_host: str | None = None
    db_port: int | None = Field(default=None, ge=1, le=65535)
    db_user: str | None = None
    db_password: SecretStr | None = None
    db_echo: bool = False
    auto_create_schema: bool = True
    upload_max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)

    auth_enabled: bool = False
    oauth_mode: Literal["jwt", "introspection"] = "jwt"
    oauth_issuer: str = ""
    oauth_audience: str = ""
    oauth_jwks_url: str = ""
    oauth_algorithm: Literal["RS256", "RS384", "RS512", "PS256", "ES256", "ES384"] = "RS256"
    oauth_introspection_url: str = ""
    oauth_client_id: str = ""
    oauth_client_secret: SecretStr = SecretStr("")
    oauth_role_claim: str = "roles"
    oauth_role_map: dict[str, Literal["VIEWER", "EDITOR", "ADMIN"]] = Field(
        default_factory=lambda: {"VIEWER": "VIEWER", "EDITOR": "EDITOR", "ADMIN": "ADMIN"}
    )
    oauth_username_claim: str = "preferred_username"

    materialise_years: int = 2

    @field_validator("db_name")
    @classmethod
    def validate_db_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Database name must not be blank")
        return value

    @field_validator("db_host", "db_port", "db_user", "db_password")
    @classmethod
    def validate_postgresql_settings(
        cls, value: str | int | SecretStr | None, info: ValidationInfo
    ) -> str | int | SecretStr | None:
        if info.data.get("db_backend") == "postgresql":
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ValueError(f"{info.field_name} is required for PostgreSQL")
            if isinstance(value, SecretStr) and not value.get_secret_value():
                raise ValueError("db_password is required for PostgreSQL")
        return value

    @property
    def db_url(self) -> URL:
        if self.db_backend == "sqlite":
            return URL.create("sqlite+aiosqlite", database=self.db_name)
        return URL.create(
            "postgresql+asyncpg",
            username=self.db_user,
            password=self.db_password.get_secret_value() if self.db_password else None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
