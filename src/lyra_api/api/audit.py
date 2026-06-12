from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import APIKeyPrincipal, AuditEventResponse


router = APIRouter(prefix="/v1/audit", tags=["audit"])


@router.get("/events", response_model=list[AuditEventResponse])
async def list_audit_events(
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("audit:read"))
    ],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AuditEventResponse]:
    records = request.app.state.database.list_audit_events(
        principal.tenant_id, limit
    )
    return [AuditEventResponse(**record) for record in records]

