from typing import Any

from lyra_api.database import Database
from lyra_api.schemas import APIKeyPrincipal


class AuditService:
    def __init__(self, database: Database):
        self.database = database

    def record(
        self,
        *,
        principal: APIKeyPrincipal | None,
        event_type: str,
        resource: str,
        decision: str,
        request_id: str,
        details: dict[str, Any] | None = None,
    ) -> str:
        return self.database.insert_audit_event(
            tenant_id=principal.tenant_id if principal else None,
            actor_key_id=principal.key_id if principal else None,
            event_type=event_type,
            resource=resource,
            decision=decision,
            request_id=request_id,
            details=details or {},
        )

