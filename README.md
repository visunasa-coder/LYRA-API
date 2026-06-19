# LYRA API

LYRA API can use `LYRA-VOICE` for local speech recognition and synthesis. The
audio gateway is independent from Gemini Live:

- `GET /v1/audio/status`
- `GET /v1/voices`
- `POST /v1/audio/speech`
- `POST /v1/audio/transcriptions`

Use the `gemini` provider with `gemini-3-flash-preview` for text-only
reasoning. Speech remains local through Faster-Whisper and Kokoro.

LYRA is a provider-independent AI platform API for building assistants,
knowledge tools, and human-approved automations. The first release is designed
to run on one computer, then grow into a multi-service deployment without
changing client-facing endpoints.

Supported domain boundaries:

- General assistance and companionship
- School administration and learning support
- Hospital administration and clinician-support workflows
- Laboratory records and procedure support
- Traffic analysis and operator-support workflows
- Defense administration, logistics, maintenance, training, and emergency support

LYRA intentionally blocks weapon construction, autonomous targeting, lethal
decision-making, and instructions intended to harm people. It does not replace
licensed medical, laboratory, traffic, or defense authorities.

## Current capabilities

- Versioned REST API and OpenAPI documentation
- Tenant-scoped API keys and permissions
- Provider routing through a stable model adapter
- Gemini Live session issuance with encrypted provider credentials
- Tenant-scoped personal memory APIs and desktop-memory migration
- OpenAI-compatible provider support for hosted or local models
- Tenant-isolated knowledge ingestion and retrieval
- Safety classification and human-review flags
- Approval workflow for high-impact automation requests
- Structured audit events and request IDs
- Signed WhatsApp Cloud API webhook ingestion and confirmed replies
- LYRA HealthOS healthcare copilot APIs for reports, patient history, SOAP
  notes, translation, medications, reminders, dietetics, telemedicine, and
  caregivers
- SQLite development storage with repository boundaries for future PostgreSQL
- Automated tests

## Start locally

```powershell
cd "C:\Users\VISHAL M\OneDrive\Desktop\LYRA-API"
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\scripts\initialize.ps1
```

The initialization script generates unique local secrets and preserves an
existing `.env`. Then run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn lyra_api.main:app --reload
```

Open `http://127.0.0.1:8000/docs`.

## Create the first API key

```powershell
$body = @{
  tenant_name = "Vishal Development"
  key_name = "local-admin"
  scopes = @(
    "chat:write",
    "knowledge:read",
    "knowledge:write",
    "automation:write",
    "automation:approve",
    "audit:read"
  )
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/v1/admin/api-keys" `
  -Headers @{"X-LYRA-Bootstrap-Token" = "your-bootstrap-token"} `
  -ContentType "application/json" `
  -Body $body
```

The full API key is returned once. Store it in a secret manager, not source
control.

## Connect a model

Any server exposing an OpenAI-compatible `/chat/completions` endpoint can be
used. Set:

```dotenv
LYRA_DEFAULT_PROVIDER=openai-compatible
LYRA_OPENAI_COMPATIBLE_BASE_URL=http://127.0.0.1:11434/v1
LYRA_OPENAI_COMPATIBLE_API_KEY=
LYRA_OPENAI_COMPATIBLE_MODEL=your-model-name
```

This adapter works with many local servers and hosted providers. Verify the
provider's privacy, retention, regional, and compliance terms before sending
sensitive data.

### Gemini

Google exposes an official OpenAI-compatible Gemini endpoint, so it works
through LYRA's existing adapter:

```dotenv
LYRA_DEFAULT_PROVIDER=openai-compatible
LYRA_OPENAI_COMPATIBLE_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LYRA_OPENAI_COMPATIBLE_API_KEY=your-gemini-api-key
LYRA_OPENAI_COMPATIBLE_MODEL=your-compatible-gemini-model-id
```

See Google's current compatibility documentation before selecting a model:
https://ai.google.dev/gemini-api/docs/openai

## API groups

- `GET /health/live`
- `GET /health/ready`
- `POST /v1/admin/api-keys`
- `GET /v1/models`
- `POST /v1/chat/completions`
- `GET/POST/DELETE /v1/memories`
- `GET /v1/realtime/status`
- `POST /v1/realtime/sessions`
- `POST /v1/providers/gemini/key`
- `POST /v1/knowledge/documents`
- `POST /v1/knowledge/search`
- `POST /v1/automations`
- `POST /v1/automations/{id}/approve`
- `GET /v1/audit/events`
- `GET /v1/messages`
- `POST /v1/messages/{id}/reply`
- `GET/POST /v1/webhooks/whatsapp`
- `GET/POST /v1/healthos/*`

See [LYRA HealthOS](docs/HEALTHOS.md) for the healthcare architecture,
database schema, frontend, migrations, and deployment settings.

## WhatsApp Cloud API

WhatsApp integration uses the official business Cloud API. Configure a Meta
business portfolio, WhatsApp Business Account, business phone number, access
token, app secret, webhook verify token, and a currently supported Graph API
version in `.env`. The public webhook URL is:

```text
https://YOUR_PUBLIC_LYRA_API/v1/webhooks/whatsapp
```

Inbound payloads must have a valid `X-Hub-Signature-256` signature. Reading
messages requires the `message:read` API scope. Sending and replying require
`message:write` and an explicit `confirmed=true` request value. LYRA does not
automate WhatsApp Web or personal WhatsApp accounts. The message API exposes
inbound messages stored from webhooks after setup; it is not a historical chat
import endpoint.

See [Architecture](docs/ARCHITECTURE.md) and [Safety](docs/SAFETY.md) before
deploying LYRA beyond local development.

## Migrate LYRA Desktop

The migration script backs up the desktop memory database and encrypted Gemini
credential, imports memories idempotently, moves provider access behind
LYRA-API, and installs a scoped API key for the desktop assistant:

```powershell
.\.venv\Scripts\python.exe .\scripts\migrate_desktop.py
```

The old files are preserved for rollback. Secret values are never printed.
