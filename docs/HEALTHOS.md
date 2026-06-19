# LYRA HealthOS

LYRA HealthOS adds a healthcare copilot surface to LYRA API under
`/v1/healthos`. It keeps existing LYRA API-key endpoints unchanged and uses
JWT bearer tokens plus role-based access control for healthcare workflows.

## Architecture

- Backend: FastAPI, SQLAlchemy 2, PostgreSQL-ready database URL, SQLite local default.
- Frontend: React, TypeScript, TailwindCSS in `frontend/`.
- Security: JWT authentication, role-based authorization, encrypted medical payloads, HMAC search tokens, consent records, audit events, and inherited rate limiting.
- AI: Provider-backed summaries/translations where configured, deterministic clinical fallbacks for local operation.

## Modules

Phase 1:
- Medical report interpreter: text/PDF/image upload path, extraction, reference range matching, patient explanation, doctor summary.
- Patient history: demographics, diagnoses, allergies, medications, surgeries, reports, timeline, secure search.
- AI medical scribe: transcript/audio ingestion, SOAP note generation, JSON/PDF export.
- Medical translator: Tamil, English, Hindi, Telugu, Malayalam, and Kannada conversations with transcript storage.

Phase 2:
- Medication management, interaction checks, missed dose tracking.
- Medication and meal reminders with food-drug alerts.
- Dietetics plans for diabetes, hypertension, and obesity.

Phase 3:
- Telemedicine session issuance, shared report IDs, consultation notes.
- Family/caregiver contacts, adherence alerts, appointment alerts, shared summaries.

## Configuration

Local development uses a separate SQLite database derived from
`LYRA_DATABASE_PATH`. Production should set:

```dotenv
LYRA_HEALTHOS_DATABASE_URL=postgresql+psycopg://user:password@host:5432/lyra_healthos
LYRA_HEALTHOS_JWT_SECRET=replace-with-a-long-random-secret
LYRA_HEALTHOS_ENCRYPTION_KEY=replace-with-a-32-plus-character-random-secret
```

Image OCR requires Pillow, pytesseract, and a Tesseract runtime on the server.
PDF extraction uses `pypdf`.

## API Groups

- `POST /v1/healthos/auth/register`
- `POST /v1/healthos/auth/login`
- `GET /v1/healthos/auth/me`
- `GET/POST/PUT /v1/healthos/patients`
- `GET/POST /v1/healthos/patients/{patient_id}/history`
- `GET /v1/healthos/patients/{patient_id}/timeline`
- `POST /v1/healthos/reports/interpret`
- `POST /v1/healthos/scribe/notes`
- `GET /v1/healthos/scribe/notes/{note_id}/export.json`
- `GET /v1/healthos/scribe/notes/{note_id}/export.pdf`
- `POST /v1/healthos/translate/conversations`
- `POST /v1/healthos/translate/conversations/{conversation_id}/turns`
- `POST /v1/healthos/medications`
- `POST /v1/healthos/reminders`
- `POST /v1/healthos/diet/plans`
- `POST /v1/healthos/telemedicine/sessions`
- `POST /v1/healthos/caregivers`
- `POST /v1/healthos/caregiver-alerts`
- `POST /v1/healthos/consents`

## Frontend

```powershell
cd frontend
npm install
npm run dev
```

Set `VITE_LYRA_API_BASE_URL` when the frontend is served from a different
origin than the API.

