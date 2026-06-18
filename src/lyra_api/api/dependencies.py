from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from lyra_api.schemas import APIKeyPrincipal


async def get_principal(
    request: Request,
    api_key: Annotated[str | None, Header(alias="X-LYRA-API-Key")] = None,
) -> APIKeyPrincipal:
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-LYRA-API-Key header.",
        )
    principal = request.app.state.api_keys.authenticate(api_key)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key.",
        )
    if not request.app.state.rate_limiter.allow(principal.key_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded.",
            headers={"Retry-After": "60"},
        )
    session_limiter = getattr(request.app.state, "session_rate_limiter", None)
    if session_limiter is not None and not session_limiter.allow(principal.key_id):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Session rate limit exceeded.",
            headers={"Retry-After": "60"},
        )
    return principal


def require_scopes(*required: str) -> Callable:
    async def dependency(
        principal: Annotated[APIKeyPrincipal, Depends(get_principal)],
    ) -> APIKeyPrincipal:
        missing = set(required) - principal.scopes
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scopes: {', '.join(sorted(missing))}",
            )
        return principal

    return dependency


def request_id(request: Request) -> str:
    return request.state.request_id
