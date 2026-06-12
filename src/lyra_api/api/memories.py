from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import APIKeyPrincipal, MemoryCreateRequest, MemoryResponse


router = APIRouter(prefix="/v1/memories", tags=["memories"])


def to_response(record: dict) -> MemoryResponse:
    return MemoryResponse(**record)


@router.get("", response_model=list[MemoryResponse])
async def list_memories(
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("memory:read"))
    ],
    query: Annotated[str, Query(max_length=4_000)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[MemoryResponse]:
    records = request.app.state.database.list_memories(
        principal.tenant_id, query, limit
    )
    return [to_response(record) for record in records]


@router.post(
    "",
    response_model=MemoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_memory(
    payload: MemoryCreateRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("memory:write"))
    ],
) -> MemoryResponse:
    record = request.app.state.database.upsert_memory(
        tenant_id=principal.tenant_id,
        content=payload.content.strip(),
        tags=payload.tags,
        source=payload.source,
        external_id=payload.external_id,
        created_at=payload.created_at.isoformat() if payload.created_at else None,
        updated_at=payload.updated_at.isoformat() if payload.updated_at else None,
    )
    request.app.state.audit.record(
        principal=principal,
        event_type="memory.upserted",
        resource=f"memory/{record['id']}",
        decision="allowed",
        request_id=request.state.request_id,
        details={
            "source": payload.source,
            "has_external_id": payload.external_id is not None,
            "tags": record["tags"],
        },
    )
    return to_response(record)


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: str,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("memory:write"))
    ],
) -> dict[str, bool]:
    deleted = request.app.state.database.delete_memory(
        principal.tenant_id, memory_id
    )
    return {"deleted": deleted}


@router.delete("/by-source/{source}/{external_id}")
async def delete_memory_by_source(
    source: str,
    external_id: str,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("memory:write"))
    ],
) -> dict[str, bool]:
    deleted = request.app.state.database.delete_memory_by_source(
        principal.tenant_id, source, external_id
    )
    return {"deleted": deleted}

