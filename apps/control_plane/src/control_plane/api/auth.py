"""Bearer-token validation for metadata reads."""

import time
from typing import Annotated
from urllib.parse import quote_plus, urlsplit

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from control_plane.config.settings import DEFAULT_ACCESS_POLICIES, Settings, get_settings

bearer = HTTPBearer(scheme_name="bearerAuth", auto_error=False)
AUTH_RESPONSES = {
    401: {
        "description": "A valid bearer access token is required when authentication is enabled.",
        "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}},
    },
    403: {"description": "The caller does not have a required role."},
}


class InvalidToken(Exception):
    pass


class ProviderUnavailable(Exception):
    pass


class TokenVerifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if not settings.oauth_issuer.strip() or not settings.oauth_audience.strip():
            raise ValueError(
                "OAuth requires CONTROL_PLANE_OAUTH_ISSUER and CONTROL_PLANE_OAUTH_AUDIENCE"
            )
        endpoint = (
            settings.oauth_jwks_url
            if settings.oauth_mode == "jwt"
            else settings.oauth_introspection_url
        )
        url = urlsplit(endpoint)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.fragment
        ):
            raise ValueError("OAuth requires a configured HTTPS JWKS or introspection URL")
        if settings.oauth_mode == "introspection" and (
            not settings.oauth_client_id or not settings.oauth_client_secret.get_secret_value()
        ):
            raise ValueError("OAuth introspection requires a client ID and secret")
        self.keys = (
            jwt.PyJWKClient(settings.oauth_jwks_url, timeout=5)
            if settings.oauth_mode == "jwt"
            else None
        )

    def verify(self, token: str) -> dict[str, object]:
        settings = self.settings
        if self.keys is not None:
            try:
                header = jwt.get_unverified_header(token)
                if header.get("alg") != settings.oauth_algorithm or not isinstance(
                    header.get("kid"), str
                ):
                    raise InvalidToken
                key = self.keys.get_signing_key(header["kid"])
                if key.algorithm_name != settings.oauth_algorithm:
                    raise InvalidToken
                claims = jwt.decode(
                    token,
                    key,
                    algorithms=[settings.oauth_algorithm],
                    issuer=settings.oauth_issuer,
                    audience=settings.oauth_audience,
                    options={"require": ["iss", "aud", "exp", "sub"]},
                )
            except jwt.PyJWKClientConnectionError as exc:
                raise ProviderUnavailable from exc
            except jwt.PyJWTError as exc:
                raise InvalidToken from exc
        else:
            try:
                response = httpx.post(
                    settings.oauth_introspection_url,
                    data={"token": token, "token_type_hint": "access_token"},
                    auth=(
                        quote_plus(settings.oauth_client_id),
                        quote_plus(settings.oauth_client_secret.get_secret_value()),
                    ),
                    timeout=5,
                )
                response.raise_for_status()
                claims = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise ProviderUnavailable from exc
            if not isinstance(claims, dict):
                raise ProviderUnavailable
            audience = claims.get("aud")
            audiences = audience if isinstance(audience, list) else [audience]
            expiry = claims.get("exp")
            if (
                claims.get("active") is not True
                or settings.oauth_audience not in audiences
                or ("iss" in claims and claims["iss"] != settings.oauth_issuer)
                or ("exp" in claims and (type(expiry) is not int or expiry <= time.time()))
            ):
                raise InvalidToken
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip() or len(subject) > 256:
            raise InvalidToken
        return claims


def mapped_roles(claims: dict[str, object], settings: Settings) -> set[str]:
    value: object = claims
    for key in settings.oauth_role_claim.split("."):
        if not isinstance(value, dict):
            return set()
        value = value.get(key)
    values = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    return {
        settings.oauth_role_map[role]
        for role in values
        if isinstance(role, str) and role in settings.oauth_role_map
    }


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    if not settings.auth_enabled:
        return
    challenge = {"WWW-Authenticate": 'Bearer realm="calendar-api"'}
    if credentials is None:
        raise HTTPException(401, "A bearer access token is required.", headers=challenge)
    verifier: TokenVerifier = request.app.state.token_verifier
    try:
        claims = verifier.verify(credentials.credentials)
    except InvalidToken as exc:
        raise HTTPException(401, "Invalid or expired access token.", headers=challenge) from exc
    except ProviderUnavailable as exc:
        raise HTTPException(500, "OAuth token validation is unavailable.") from exc
    operation = getattr(request.scope.get("route"), "name", None)
    if operation not in DEFAULT_ACCESS_POLICIES:
        raise HTTPException(500, "No access policy is defined for this operation.")
    policy = settings.access_policies.get(operation, DEFAULT_ACCESS_POLICIES[operation])
    if policy != "any" and not mapped_roles(claims, settings).intersection(policy):
        raise HTTPException(403, "The access token does not have a required role.")
