from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import (
    APIKeyPrincipal,
    KnowledgeDocumentCreate,
    KnowledgeDocumentResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)


router = APIRouter(prefix="/v1/knowledge", tags=["knowledge"])


@router.post(
    "/documents",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_document(
    payload: KnowledgeDocumentCreate,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("knowledge:write"))
    ],
) -> KnowledgeDocumentResponse:
    if len(payload.content) > request.app.state.settings.max_document_characters:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Document exceeds the configured character limit.",
        )
    result = request.app.state.knowledge.add_document(
        tenant_id=principal.tenant_id,
        domain=payload.domain,
        title=payload.title,
        content=payload.content,
        source_uri=payload.source_uri,
        metadata=payload.metadata,
    )
    request.app.state.audit.record(
        principal=principal,
        event_type="knowledge.document_created",
        resource=f"knowledge/document/{result['id']}",
        decision="allowed",
        request_id=request.state.request_id,
        details={
            "domain": payload.domain.value,
            "title": payload.title,
            "chunk_count": result["chunk_count"],
        },
    )
    return KnowledgeDocumentResponse(**result)


@router.post("/search", response_model=KnowledgeSearchResponse)
async def search_knowledge(
    payload: KnowledgeSearchRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("knowledge:read"))
    ],
) -> KnowledgeSearchResponse:
    results = request.app.state.knowledge.search(
        tenant_id=principal.tenant_id,
        domain=payload.domain,
        query=payload.query,
        limit=payload.limit,
    )
    return KnowledgeSearchResponse(results=results)

