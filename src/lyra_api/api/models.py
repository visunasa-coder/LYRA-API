from typing import Annotated

from fastapi import APIRouter, Depends, Request

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import APIKeyPrincipal, ModelInfo


router = APIRouter(prefix="/v1", tags=["models"])


@router.get("/models", response_model=list[ModelInfo])
async def list_models(
    request: Request,
    _: Annotated[APIKeyPrincipal, Depends(require_scopes("chat:write"))],
) -> list[ModelInfo]:
    return request.app.state.providers.list_models()

