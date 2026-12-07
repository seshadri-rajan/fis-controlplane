from datetime import UTC, datetime, timedelta

import jwt
import pytest
from control_plane.api.auth import InvalidToken, ProviderUnavailable
from control_plane.api.schemas.metadata import TotalCount
from control_plane.config.settings import get_settings
from control_plane.infra.database.metadata_repository import MetadataRepository
from control_plane.main import app
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CONTROL_PLANE_AUTH_ENABLED", "true")
    monkeypatch.setenv("CONTROL_PLANE_OAUTH_ISSUER", "https://issuer.example")
    monkeypatch.setenv("CONTROL_PLANE_OAUTH_AUDIENCE", "metadata-api")
    monkeypatch.setenv("CONTROL_PLANE_OAUTH_JWKS_URL", "https://issuer.example/keys")

    async def empty_search(self, **_filters):
        return [], TotalCount(total_records=0)

    monkeypatch.setattr(MetadataRepository, "search_dags", empty_search)
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def test_metadata_requires_bearer_token(client, monkeypatch) -> None:
    assert client.get("/v1/dags").status_code == 401

    def reject(_token):
        raise InvalidToken

    monkeypatch.setattr(app.state.token_verifier, "verify", reject)
    assert client.get("/v1/dags", headers={"Authorization": "Bearer invalid"}).status_code == 401

    monkeypatch.setattr(app.state.token_verifier, "verify", lambda _token: {"sub": "viewer"})
    assert (
        client.get(
            "/v1/dags?date=2026-12-05", headers={"Authorization": "Bearer valid"}
        ).status_code
        == 200
    )


def test_identity_provider_failure_is_not_reported_as_empty_results(client, monkeypatch) -> None:
    def unavailable(_token):
        raise ProviderUnavailable

    monkeypatch.setattr(app.state.token_verifier, "verify", unavailable)
    assert client.get("/v1/dags", headers={"Authorization": "Bearer token"}).status_code == 500


def test_metadata_verifies_jwt_signature_and_audience(client, monkeypatch) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = jwt.PyJWK.from_dict(
        jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    )
    monkeypatch.setattr(app.state.token_verifier.keys, "get_signing_key", lambda _kid: public_key)
    claims = {
        "iss": "https://issuer.example",
        "aud": "metadata-api",
        "sub": "viewer",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }

    def request_token(token_claims):
        token = jwt.encode(token_claims, key, algorithm="RS256", headers={"kid": "test-key"})
        return client.get("/v1/dags?date=2026-12-05", headers={"Authorization": f"Bearer {token}"})

    assert request_token(claims).status_code == 200
    assert request_token({**claims, "aud": "other-api"}).status_code == 401
    settings = get_settings()
    settings.access_policies = {"search_dags": ["VIEWER"]}
    settings.oauth_role_map = {"Calendar.Read": "VIEWER"}
    assert request_token(claims).status_code == 403
    assert request_token({**claims, "roles": ["Calendar.Read"]}).status_code == 200


def test_configured_roles_for_metadata_endpoints(client, monkeypatch) -> None:
    settings = get_settings()
    settings.oauth_role_claim = "realm_access.roles"
    settings.oauth_role_map = {"readers": "VIEWER", "writers": "EDITOR"}
    settings.access_policies = {
        "search_dags": ["VIEWER"],
        "get_dag_details": ["EDITOR"],
    }
    monkeypatch.setattr(
        app.state.token_verifier,
        "verify",
        lambda token: {"sub": token, "realm_access": {"roles": [token]}},
    )
    def headers(role):
        return {"Authorization": f"Bearer {role}"}

    for path in (
        "/v1/dags", "/v1/FFIO/dags/x", "/v1/FFIO/dags/x/tasks/y",
    ):
        assert client.get(path).status_code == 401
    assert client.get("/v1/dags?date=2026-12-05", headers=headers("writers")).status_code == 403
    assert client.get("/v1/dags?date=2026-12-05", headers=headers("readers")).status_code == 200
    assert client.get("/v1/FFIO/dags/x", headers=headers("readers")).status_code == 403
    assert client.get("/v1/FFIO/dags/x", headers=headers("writers")).status_code == 404
    assert client.get("/health").status_code == 200
    schema = client.get("/openapi.json").json()
    for path in ("/v1/dags", "/v1/{source}/dags/{dag_id}"):
        operation = schema["paths"][path]["get"]
        assert operation["security"] == [{"bearerAuth": []}]
        assert "401" in operation["responses"] and "403" in operation["responses"]


def test_disabled_auth_bypasses_access_policy(monkeypatch) -> None:
    monkeypatch.setenv("CONTROL_PLANE_AUTH_ENABLED", "false")
    monkeypatch.setenv("CONTROL_PLANE_ACCESS_POLICIES", '{"search_dags":["ADMIN"]}')

    async def empty_search(self, **_filters):
        return [], TotalCount(total_records=0)

    monkeypatch.setattr(MetadataRepository, "search_dags", empty_search)
    get_settings.cache_clear()
    try:
        with TestClient(app) as test_client:
            assert test_client.get("/v1/dags?date=2026-12-05").status_code == 200
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize(
    "policy",
    ['{"search_dags":[]}', '{"search_dags":["UNKNOWN"]}', '{"search_dag":"any"}'],
)
def test_invalid_access_policies_fail_startup(monkeypatch, policy) -> None:
    monkeypatch.setenv("CONTROL_PLANE_ACCESS_POLICIES", policy)
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError), TestClient(app):
            pytest.fail("The application started with invalid access policies")
    finally:
        get_settings.cache_clear()
