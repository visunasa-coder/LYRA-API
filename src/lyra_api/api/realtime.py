import asyncio
import time
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import (
    APIKeyPrincipal,
    ProviderKeyRequest,
    RealtimeSessionRequest,
    RealtimeSessionResponse,
    RealtimeStatusResponse,
)


router = APIRouter(prefix="/v1", tags=["realtime"])


@router.get("/realtime/status", response_model=RealtimeStatusResponse)
async def realtime_status(
    request: Request,
    _: Annotated[
        APIKeyPrincipal, Depends(require_scopes("realtime:write"))
    ],
) -> RealtimeStatusResponse:
    service = request.app.state.realtime
    return RealtimeStatusResponse(
        configured=service.configured,
        model=service.default_model,
    )


@router.post(
    "/realtime/sessions",
    response_model=RealtimeSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_realtime_session(
    payload: RealtimeSessionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("realtime:write"))
    ],
) -> RealtimeSessionResponse:
    started = time.monotonic()
    try:
        result = await asyncio.to_thread(
            request.app.state.realtime.create_session,
            payload,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_428_PRECONDITION_REQUIRED,
            detail=str(error),
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini Live session provisioning failed.",
        ) from error

    background_tasks.add_task(
        request.app.state.audit.record,
        principal=principal,
        event_type="realtime.session_created",
        resource="realtime/session",
        decision="allowed",
        request_id=request.state.request_id,
        details={
            "model": result.model,
            "tool_count": len(payload.tools),
            "latency_ms": round((time.monotonic() - started) * 1_000),
        },
    )
    request.app.state.metrics.observe(
        "realtime.session_created",
        (time.monotonic() - started) * 1_000,
        ok=True,
    )
    return result


@router.post("/providers/gemini/key")
async def configure_gemini_key(
    payload: ProviderKeyRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("provider:write"))
    ],
) -> dict[str, bool]:
    try:
        request.app.state.realtime.set_api_key(payload.key)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    request.app.state.audit.record(
        principal=principal,
        event_type="provider.gemini_configured",
        resource="provider/gemini",
        decision="allowed",
        request_id=request.state.request_id,
        details={},
    )
    return {"configured": True}
