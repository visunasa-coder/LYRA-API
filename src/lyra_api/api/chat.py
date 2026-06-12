from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import (
    APIKeyPrincipal,
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from lyra_api.services.chat import PolicyBlockedError


router = APIRouter(prefix="/v1/chat", tags=["chat"])


@router.post("/completions", response_model=ChatCompletionResponse)
async def create_chat_completion(
    payload: ChatCompletionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("chat:write"))
    ],
) -> ChatCompletionResponse:
    try:
        result = await request.app.state.chat.complete(
            tenant_id=principal.tenant_id,
            request_id=request.state.request_id,
            payload=payload,
        )
    except PolicyBlockedError as error:
        request.app.state.audit.record(
            principal=principal,
            event_type="chat.blocked",
            resource="chat/completions",
            decision="blocked",
            request_id=request.state.request_id,
            details={
                "domain": payload.domain.value,
                "categories": error.result.blocked_categories,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Request blocked by LYRA safety policy.",
                "safety": error.result.model_dump(mode="json"),
            },
        ) from error
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Model provider request failed: {error.__class__.__name__}",
        ) from error

    background_tasks.add_task(
        request.app.state.audit.record,
        principal=principal,
        event_type="chat.completed",
        resource=f"chat/{result.id}",
        decision="allowed",
        request_id=request.state.request_id,
        details={
            "domain": payload.domain.value,
            "provider": result.provider,
            "model": result.model,
            "risk_level": result.safety.risk_level.value,
            "requires_human_review": result.safety.requires_human_review,
            "knowledge_results": len(result.citations),
        },
    )
    return result
