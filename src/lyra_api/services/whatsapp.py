from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any

import httpx


class WhatsAppError(RuntimeError):
    pass


class WhatsAppService:
    def __init__(
        self,
        *,
        access_token: str | None,
        phone_number_id: str | None,
        graph_version: str | None,
        verify_token: str | None,
        app_secret: str | None,
        client: httpx.AsyncClient | None = None,
    ):
        self.access_token = (access_token or "").strip()
        self.phone_number_id = (phone_number_id or "").strip()
        self.graph_version = (graph_version or "").strip().lstrip("/")
        self.verify_token = (verify_token or "").strip()
        self.app_secret = (app_secret or "").strip()
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(timeout=30.0)

    @property
    def configured(self) -> bool:
        return bool(
            self.access_token and self.phone_number_id and self.graph_version
        )

    @property
    def webhook_configured(self) -> bool:
        return bool(self.verify_token and self.app_secret)

    def verify_challenge(
        self,
        *,
        mode: str | None,
        token: str | None,
        challenge: str | None,
    ) -> str:
        if (
            mode != "subscribe"
            or not token
            or not self.verify_token
            or not hmac.compare_digest(token, self.verify_token)
            or challenge is None
        ):
            raise WhatsAppError("WhatsApp webhook verification failed.")
        return challenge

    def validate_signature(self, body: bytes, signature: str | None) -> None:
        if not self.app_secret:
            raise WhatsAppError("WhatsApp webhook signing is not configured.")
        if not signature or not signature.startswith("sha256="):
            raise WhatsAppError("Missing WhatsApp webhook signature.")
        expected = "sha256=" + hmac.new(
            self.app_secret.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise WhatsAppError("Invalid WhatsApp webhook signature.")

    def parse_incoming(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value") or {}
                metadata = value.get("metadata") or {}
                recipient = str(
                    metadata.get("display_phone_number")
                    or metadata.get("phone_number_id")
                    or self.phone_number_id
                )
                for item in value.get("messages", []):
                    provider_id = str(item.get("id") or "").strip()
                    sender = str(item.get("from") or "").strip()
                    if not provider_id or not sender:
                        continue
                    message_type = str(item.get("type") or "unknown")
                    if message_type == "text":
                        body = str((item.get("text") or {}).get("body") or "")
                    else:
                        body = f"[{message_type} message]"
                    timestamp = item.get("timestamp")
                    try:
                        sent_at = datetime.fromtimestamp(
                            int(timestamp), UTC
                        ).isoformat()
                    except (TypeError, ValueError, OSError):
                        sent_at = None
                    messages.append(
                        {
                            "provider": "whatsapp",
                            "provider_message_id": provider_id,
                            "conversation_id": sender,
                            "sender": sender,
                            "recipient": recipient,
                            "body": body,
                            "direction": "inbound",
                            "status": "received",
                            "sent_at": sent_at,
                            "raw": item,
                        }
                    )
        return messages

    async def send_text(
        self,
        *,
        recipient: str,
        body: str,
        reply_to_provider_id: str | None = None,
    ) -> dict[str, Any]:
        if not self.configured:
            raise WhatsAppError("WhatsApp Cloud API is not configured.")
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }
        if reply_to_provider_id:
            payload["context"] = {"message_id": reply_to_provider_id}
        try:
            response = await self.client.post(
                (
                    f"https://graph.facebook.com/{self.graph_version}/"
                    f"{self.phone_number_id}/messages"
                ),
                headers={"Authorization": f"Bearer {self.access_token}"},
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise WhatsAppError("WhatsApp Cloud API send failed.") from error
        try:
            provider_message_id = str(result["messages"][0]["id"])
        except (KeyError, IndexError, TypeError) as error:
            raise WhatsAppError(
                "WhatsApp Cloud API returned an invalid send response."
            ) from error
        return {
            "provider_message_id": provider_message_id,
            "status": "accepted",
            "raw": result,
        }

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()
