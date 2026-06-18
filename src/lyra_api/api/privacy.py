from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import APIKeyPrincipal


router = APIRouter(prefix="/v1/privacy", tags=["privacy"])


@router.get("/export")
async def export_user_data(
    request: Request,
    principal: Annotated[APIKeyPrincipal, Depends(require_scopes("audit:read"))],
) -> dict[str, Any]:
    return {
        "tenant_id": principal.tenant_id,
        "exported_at": datetime.now(UTC).isoformat(),
        "data": request.app.state.database.export_tenant_data(principal.tenant_id),
    }


@router.delete("/data")
async def delete_user_data(
    request: Request,
    principal: Annotated[APIKeyPrincipal, Depends(require_scopes("audit:read"))],
) -> dict[str, Any]:
    counts = request.app.state.database.delete_tenant_data(principal.tenant_id)
    return {"deleted": True, "counts": counts}


@router.delete("/retention")
async def apply_retention_policy(request: Request) -> dict[str, Any]:
    retention_days = request.app.state.settings.data_retention_days
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    return {
        "retention_days": retention_days,
        "purged": request.app.state.database.purge_older_than(
            cutoff_iso=cutoff.isoformat()
        ),
    }
