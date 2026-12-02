"""Bearer authentication and write authorization for the management API."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from calendar_service.config.dependency import SettingsDep
from calendar_service.config.settings import DEFAULT_ACCESS_POLICIES, CalendarOperation, Settings
from calendar_service.infra.security.oauth import (
    InvalidToken,
    Principal,
    ProviderUnavailable,
    TokenVerifier,
    principal_from_claims,
)

bearer = HTTPBearer(scheme_name="bearerAuth", auto_error=False)


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    settings: SettingsDep,
) -> Principal:
    if not settings.auth_enabled:
        return Principal("local-development", frozenset({"ADMIN"}))
    challenge = {"WWW-Authenticate": 'Bearer realm="calendar-api"'}
    if credentials is None:
        raise HTTPException(401, "A bearer access token is required.", headers=challenge)
    verifier: TokenVerifier | None = getattr(request.app.state, "token_verifier", None)
    if verifier is None:
        raise HTTPException(500, "OAuth token validation is unavailable.")
    try:
        principal = principal_from_claims(verifier.claims(credentials.credentials), settings)
    except InvalidToken as exc:
        raise HTTPException(401, "Invalid or expired access token.", headers=challenge) from exc
    except ProviderUnavailable as exc:
        raise HTTPException(500, "OAuth token validation is unavailable.") from exc
    route = request.scope.get("route")
    operation = getattr(route, "name", None)
    if operation not in DEFAULT_ACCESS_POLICIES:
        raise HTTPException(500, "No access policy is defined for this operation.")
    authorize_operation(principal, settings, operation)
    return principal


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def authorize_operation(user: Principal, settings: Settings, operation: CalendarOperation) -> None:
    if not settings.auth_enabled:
        return
    policy = settings.access_policies.get(operation, DEFAULT_ACCESS_POLICIES[operation])
    if policy != "any" and not user.roles.intersection(policy):
        raise HTTPException(403, "The access token does not have a required role.")
