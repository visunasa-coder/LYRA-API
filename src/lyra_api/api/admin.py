from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, status

from lyra_api.schemas import APIKeyCreateRequest, APIKeyCreateResponse
from lyra_api.security import constant_time_equal


router = APIRouter(prefix="/v1/admin", tags=["administration"])


@router.post(
    "/api-keys",
    response_model=APIKeyCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_api_key(
    payload: APIKeyCreateRequest,
    request: Request,
    bootstrap_token: Annotated[
        str | None, Header(alias="X-LYRA-Bootstrap-Token")
    ] = None,
) -> APIKeyCreateResponse:
    expected_secret = request.app.state.settings.bootstrap_admin_token
    if expected_secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Bootstrap key creation is disabled until configured.",
        )
    if not bootstrap_token or not constant_time_equal(
        bootstrap_token, expected_secret.get_secret_value()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bootstrap token.",
        )

    try:
        result = request.app.state.api_keys.create_key(
            tenant_name=payload.tenant_name,
            key_name=payload.key_name,
            scopes=payload.scopes,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error

    request.app.state.database.insert_audit_event(
        tenant_id=result.tenant_id,
        actor_key_id=None,
        event_type="api_key.created",
        resource=f"api_key/{result.id}",
        decision="allowed",
        request_id=request.state.request_id,
        details={"key_name": result.key_name, "scopes": result.scopes},
    )
    return result

