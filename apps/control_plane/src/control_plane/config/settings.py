"""Control-plane authentication settings."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Role = Literal["VIEWER", "EDITOR", "ADMIN"]
AccessPolicy = Literal["any"] | Annotated[list[Role], Field(min_length=1)]
ControlPlaneOperation = Literal[
    "search_dags", "get_dag_details", "get_task_details",
]
DEFAULT_ACCESS_POLICIES: dict[ControlPlaneOperation, AccessPolicy] = {
    "search_dags": "any",
    "get_dag_details": "any",
    "get_task_details": "any",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONTROL_PLANE_", env_file=".env", extra="ignore")

    db_url: str = "postgresql+asyncpg://localhost:5432/control_plane"
    db_schema: str = Field(
        default="controlplane", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=63
    )
    db_dag_info_function: str = Field(
        default="get_dag_info", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=63
    )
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
    oauth_role_map: dict[str, Role] = Field(
        default_factory=lambda: {"VIEWER": "VIEWER", "EDITOR": "EDITOR", "ADMIN": "ADMIN"}
    )
    access_policies: dict[ControlPlaneOperation, AccessPolicy] = Field(default_factory=dict)


@lru_cache
def get_settings() -> Settings:
    return Settings()
