import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from conftest import auth, issue_key
from lyra_api.config import Settings
from lyra_api.main import create_app
from lyra_api.services.whatsapp import WhatsAppError, WhatsAppService


class FakeWhatsAppService:
    configured = True
    webhook_configured = True
    phone_number_id = "15550001111"

    def verify_challenge(self, *, mode, token, challenge):
        if mode != "subscribe" or token != "verify-me":
            raise WhatsAppError("verification failed")
        return challenge

    def validate_signature(self, _body, signature):
        if signature != "sha256=test":
            raise WhatsAppError("bad signature")

    def parse_incoming(self, payload):
        return WhatsAppService(
            access_token=None,
            phone_number_id=self.phone_number_id,
            graph_version=None,
            verify_token=None,
            app_secret=None,
        ).parse_incoming(payload)

    async def send_text(self, *, recipient, body, reply_to_provider_id=None):
        return {
            "provider_message_id": "wamid.outbound",
            "status": "accepted",
            "raw": {
                "messages": [{"id": "wamid.outbound"}],
                "recipient": recipient,
                "body": body,
                "reply_to": reply_to_provider_id,
            },
        }

    async def close(self):
        return None


def test_whatsapp_webhook_and_confirmed_reply(tmp_path):
    settings = Settings(
        environment="test",
        database_path=tmp_path / "messages.db",
        gemini_secret_path=tmp_path / "gemini.dpapi",
        bootstrap_admin_token="test-bootstrap-token",
        key_hash_secret="test-key-secret",
        rate_limit_per_minute=1000,
    )
    with TestClient(
        create_app(settings, whatsapp_service=FakeWhatsAppService())
    ) as client:
        key = issue_key(client, tenant_name="LYRA Personal")
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "metadata": {
                                    "display_phone_number": "15550001111"
                                },
                                "messages": [
                                    {
                                        "from": "15550002222",
                                        "id": "wamid.inbound",
                                        "timestamp": "1760000000",
                                        "type": "text",
                                        "text": {"body": "Can you call me?"},
                                    }
                                ],
                            }
                        }
                    ]
                }
            ]
        }
        webhook = client.post(
            "/v1/webhooks/whatsapp",
            headers={"X-Hub-Signature-256": "sha256=test"},
            json=payload,
        )
        assert webhook.status_code == 200, webhook.text
        messages = client.get(
            "/v1/messages?provider=whatsapp",
            headers=auth(key),
        )
        assert messages.status_code == 200, messages.text
        inbound = messages.json()[0]
        assert inbound["body"] == "Can you call me?"

        rejected = client.post(
            f"/v1/messages/{inbound['id']}/reply",
            headers=auth(key),
            json={"body": "I will call shortly.", "confirmed": False},
        )
        assert rejected.status_code == 409
        reply = client.post(
            f"/v1/messages/{inbound['id']}/reply",
            headers=auth(key),
            json={"body": "I will call shortly.", "confirmed": True},
        )
        assert reply.status_code == 200, reply.text
        assert reply.json()["direction"] == "outbound"


def test_whatsapp_signature_validation():
    body = json.dumps({"entry": []}).encode()
    service = WhatsAppService(
        access_token=None,
        phone_number_id=None,
        graph_version=None,
        verify_token="verify",
        app_secret="secret",
    )
    signature = "sha256=" + hmac.new(
        b"secret", body, hashlib.sha256
    ).hexdigest()
    service.validate_signature(body, signature)
