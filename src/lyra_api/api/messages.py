from __future__ import annotations

from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)

from lyra_api.api.dependencies import require_scopes
from lyra_api.database import utc_now
from lyra_api.schemas import (
    APIKeyPrincipal,
    MessageProviderStatus,
    MessageReplyRequest,
    MessageResponse,
    MessageSendRequest,
)
from lyra_api.services.whatsapp import WhatsAppError


router = APIRouter(prefix="/v1/messages", tags=["messages"])
webhook_router = APIRouter(
    prefix="/v1/webhooks/whatsapp",
    tags=["webhooks"],
)


def to_response(record: dict[str, Any]) -> MessageResponse:
    return MessageResponse(**record)


@router.get("/status", response_model=list[MessageProviderStatus])
async def message_status(
    request: Request,
    _principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("message:read"))
    ],
) -> list[MessageProviderStatus]:
    service = request.app.state.whatsapp
    return [
        MessageProviderStatus(
            provider="whatsapp",
            configured=service.configured and service.webhook_configured,
            inbound_available=service.webhook_configured,
            outbound_available=service.configured,
        )
    ]


@router.get("", response_model=list[MessageResponse])
async def list_messages(
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("message:read"))
    ],
    provider: Annotated[str | None, Query(max_length=40)] = None,
    query: Annotated[str, Query(max_length=500)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[MessageResponse]:
    records = request.app.state.database.list_messages(
        principal.tenant_id,
        provider=provider,
        query=query,
        limit=limit,
    )
    return [to_response(record) for record in records]


@router.get("/{message_id}", response_model=MessageResponse)
async def get_message(
    message_id: str,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("message:read"))
    ],
) -> MessageResponse:
    try:
        record = request.app.state.database.get_message(
            principal.tenant_id, message_id
        )
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found.",
        ) from error
    return to_response(record)


def require_confirmation(confirmed: bool) -> None:
    if not confirmed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sending a message requires explicit user confirmation.",
        )


@router.post("/{message_id}/reply", response_model=MessageResponse)
async def reply_to_message(
    message_id: str,
    payload: MessageReplyRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("message:write"))
    ],
) -> MessageResponse:
    require_confirmation(payload.confirmed)
    try:
        original = request.app.state.database.get_message(
            principal.tenant_id, message_id
        )
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found.",
        ) from error
    if original["provider"] != "whatsapp":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This provider is not supported by the WhatsApp gateway.",
        )
    recipient = (
        original["sender"]
        if original["direction"] == "inbound"
        else original["recipient"]
    )
    try:
        sent = await request.app.state.whatsapp.send_text(
            recipient=recipient,
            body=payload.body,
            reply_to_provider_id=original["provider_message_id"],
        )
    except WhatsAppError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    record = request.app.state.database.upsert_message(
        tenant_id=principal.tenant_id,
        provider="whatsapp",
        provider_message_id=sent["provider_message_id"],
        conversation_id=original["conversation_id"],
        sender=original["recipient"],
        recipient=recipient,
        body=payload.body,
        direction="outbound",
        status=sent["status"],
        sent_at=utc_now(),
        raw=sent["raw"],
    )
    request.app.state.audit.record(
        principal=principal,
        event_type="message.replied",
        resource=f"message/{record['id']}",
        decision="allowed",
        request_id=request.state.request_id,
        details={"provider": "whatsapp", "reply_to": message_id},
    )
    return to_response(record)


@router.post("", response_model=MessageResponse)
async def send_message(
    payload: MessageSendRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("message:write"))
    ],
) -> MessageResponse:
    require_confirmation(payload.confirmed)
    if payload.provider.strip().lower() != "whatsapp":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only WhatsApp is supported by this gateway.",
        )
    try:
        sent = await request.app.state.whatsapp.send_text(
            recipient=payload.recipient,
            body=payload.body,
        )
    except WhatsAppError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    record = request.app.state.database.upsert_message(
        tenant_id=principal.tenant_id,
        provider="whatsapp",
        provider_message_id=sent["provider_message_id"],
        conversation_id=payload.recipient,
        sender=request.app.state.whatsapp.phone_number_id,
        recipient=payload.recipient,
        body=payload.body,
        direction="outbound",
        status=sent["status"],
        sent_at=utc_now(),
        raw=sent["raw"],
    )
    request.app.state.audit.record(
        principal=principal,
        event_type="message.sent",
        resource=f"message/{record['id']}",
        decision="allowed",
        request_id=request.state.request_id,
        details={"provider": "whatsapp"},
    )
    return to_response(record)


@webhook_router.get("")
async def verify_whatsapp_webhook(
    request: Request,
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> Response:
    try:
        verified = request.app.state.whatsapp.verify_challenge(
            mode=mode,
            token=token,
            challenge=challenge,
        )
    except WhatsAppError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    return Response(content=verified, media_type="text/plain")


@webhook_router.post("")
async def receive_whatsapp_webhook(
    request: Request,
    signature: Annotated[
        str | None, Header(alias="X-Hub-Signature-256")
    ] = None,
) -> dict[str, Any]:
    body = await request.body()
    try:
        request.app.state.whatsapp.validate_signature(body, signature)
        payload = await request.json()
        incoming = request.app.state.whatsapp.parse_incoming(payload)
    except (WhatsAppError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
        ) from error
    tenant_id = request.app.state.whatsapp_tenant_id
    for item in incoming:
        request.app.state.database.upsert_message(
            tenant_id=tenant_id,
            **item,
        )
    if incoming:
        request.app.state.database.insert_audit_event(
            tenant_id=tenant_id,
            actor_key_id=None,
            event_type="message.webhook_received",
            resource="webhooks/whatsapp",
            decision="accepted",
            request_id=request.state.request_id,
            details={"messages": len(incoming)},
        )
    return {"accepted": True, "messages": len(incoming)}
