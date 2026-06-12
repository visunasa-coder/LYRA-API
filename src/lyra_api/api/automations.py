from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import (
    APIKeyPrincipal,
    AutomationCreateRequest,
    AutomationResponse,
)


router = APIRouter(prefix="/v1/automations", tags=["automations"])


def to_response(record: dict) -> AutomationResponse:
    return AutomationResponse(**record)


@router.post(
    "",
    response_model=AutomationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_automation(
    payload: AutomationCreateRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("automation:write"))
    ],
) -> AutomationResponse:
    safety = request.app.state.policy.automation_risk(
        payload.domain, payload.action
    )
    if not safety.allowed:
        request.app.state.audit.record(
            principal=principal,
            event_type="automation.blocked",
            resource="automations",
            decision="blocked",
            request_id=request.state.request_id,
            details={
                "domain": payload.domain.value,
                "categories": safety.blocked_categories,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Automation blocked by LYRA safety policy.",
                "safety": safety.model_dump(mode="json"),
            },
        )

    record = request.app.state.database.insert_automation(
        tenant_id=principal.tenant_id,
        domain=payload.domain.value,
        action=payload.action,
        payload=payload.payload,
        justification=payload.justification,
        risk_level=safety.risk_level.value,
        requested_by=principal.key_id,
    )
    request.app.state.audit.record(
        principal=principal,
        event_type="automation.requested",
        resource=f"automation/{record['id']}",
        decision="pending_approval",
        request_id=request.state.request_id,
        details={
            "domain": payload.domain.value,
            "action": payload.action,
            "risk_level": safety.risk_level.value,
        },
    )
    return to_response(record)


@router.post("/{automation_id}/approve", response_model=AutomationResponse)
async def approve_automation(
    automation_id: str,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("automation:approve"))
    ],
) -> AutomationResponse:
    try:
        record = request.app.state.database.approve_automation(
            principal.tenant_id, automation_id, principal.key_id
        )
    except KeyError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Automation request not found.",
        ) from error
    except PermissionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    request.app.state.audit.record(
        principal=principal,
        event_type="automation.approved",
        resource=f"automation/{record['id']}",
        decision="approved",
        request_id=request.state.request_id,
        details={"domain": record["domain"], "action": record["action"]},
    )
    return to_response(record)

