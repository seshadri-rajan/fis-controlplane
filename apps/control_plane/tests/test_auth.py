from datetime import UTC, datetime, timedelta

import jwt
import pytest
from control_plane.api.auth import InvalidToken, ProviderUnavailable
from control_plane.config.settings import get_settings
from control_plane.main import app
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CONTROL_PLANE_AUTH_ENABLED", "true")
    monkeypatch.setenv("CONTROL_PLANE_OAUTH_ISSUER", "https://issuer.example")
    monkeypatch.setenv("CONTROL_PLANE_OAUTH_AUDIENCE", "metadata-api")
    monkeypatch.setenv("CONTROL_PLANE_OAUTH_JWKS_URL", "https://issuer.example/keys")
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

    monkeypatch.setattr(app.state.token_verifier, "verify", lambda _token: None)
    assert client.get("/v1/dags", headers={"Authorization": "Bearer valid"}).status_code == 200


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
        return client.get("/v1/dags", headers={"Authorization": f"Bearer {token}"})

    assert request_token(claims).status_code == 200
    assert request_token({**claims, "aud": "other-api"}).status_code == 401
