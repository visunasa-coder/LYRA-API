-- LYRA HealthOS baseline schema.
-- The application uses SQLAlchemy metadata for SQLite and PostgreSQL creation.
-- This file documents the PostgreSQL baseline migration for audited deploys.

CREATE TABLE IF NOT EXISTS healthos_users (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash VARCHAR(512) NOT NULL,
    role VARCHAR(40) NOT NULL,
    full_name VARCHAR(200) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_patients (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36),
    external_id VARCHAR(120),
    demographics_ciphertext TEXT NOT NULL,
    search_tokens TEXT NOT NULL DEFAULT '',
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_consents (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL REFERENCES healthos_patients(id) ON DELETE CASCADE,
    granted_to_user_id VARCHAR(36),
    granted_to_email VARCHAR(320),
    scope VARCHAR(80) NOT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'active',
    expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_patient_history (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL REFERENCES healthos_patients(id) ON DELETE CASCADE,
    kind VARCHAR(40) NOT NULL,
    title VARCHAR(240) NOT NULL,
    details_ciphertext TEXT NOT NULL,
    occurred_at TIMESTAMPTZ,
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_medical_reports (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36),
    uploaded_by VARCHAR(36) NOT NULL,
    filename VARCHAR(300),
    content_type VARCHAR(120) NOT NULL DEFAULT 'text/plain',
    status VARCHAR(40) NOT NULL DEFAULT 'interpreted',
    extracted_text_ciphertext TEXT NOT NULL,
    values_ciphertext TEXT NOT NULL,
    patient_explanation_ciphertext TEXT NOT NULL,
    doctor_summary_ciphertext TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_scribe_notes (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36),
    created_by VARCHAR(36) NOT NULL,
    source_type VARCHAR(40) NOT NULL,
    transcript_ciphertext TEXT NOT NULL,
    soap_ciphertext TEXT NOT NULL,
    summary_ciphertext TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_translation_conversations (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36),
    created_by VARCHAR(36) NOT NULL,
    mode VARCHAR(40) NOT NULL DEFAULT 'patient',
    source_lang VARCHAR(40) NOT NULL DEFAULT 'auto',
    target_lang VARCHAR(40) NOT NULL DEFAULT 'English',
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_translation_turns (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    conversation_id VARCHAR(36) NOT NULL REFERENCES healthos_translation_conversations(id) ON DELETE CASCADE,
    speaker_role VARCHAR(40) NOT NULL DEFAULT 'patient',
    source_lang VARCHAR(40) NOT NULL,
    target_lang VARCHAR(40) NOT NULL,
    original_ciphertext TEXT NOT NULL,
    translated_ciphertext TEXT NOT NULL,
    provider VARCHAR(80) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_medications (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    created_by VARCHAR(36) NOT NULL,
    name_ciphertext TEXT NOT NULL,
    dosage_ciphertext TEXT NOT NULL,
    route VARCHAR(80),
    schedule_ciphertext TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    start_date TIMESTAMPTZ,
    end_date TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_dose_events (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    medication_id VARCHAR(36) NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    taken_at TIMESTAMPTZ,
    status VARCHAR(40) NOT NULL DEFAULT 'scheduled',
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_reminders (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    medication_id VARCHAR(36),
    reminder_type VARCHAR(40) NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    message_ciphertext TEXT NOT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'scheduled',
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_diet_plans (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    created_by VARCHAR(36) NOT NULL,
    condition VARCHAR(80) NOT NULL,
    plan_ciphertext TEXT NOT NULL,
    nutrition_ciphertext TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_telemedicine_sessions (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    doctor_user_id VARCHAR(36),
    created_by VARCHAR(36) NOT NULL,
    scheduled_at TIMESTAMPTZ,
    status VARCHAR(40) NOT NULL DEFAULT 'scheduled',
    video_room_id VARCHAR(120) NOT NULL UNIQUE,
    access_token_hash VARCHAR(128) NOT NULL,
    report_ids_ciphertext TEXT NOT NULL,
    notes_ciphertext TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_caregiver_contacts (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    name_ciphertext TEXT NOT NULL,
    relationship VARCHAR(80) NOT NULL,
    phone_ciphertext TEXT,
    email_ciphertext TEXT,
    notify_medication BOOLEAN NOT NULL DEFAULT TRUE,
    notify_appointments BOOLEAN NOT NULL DEFAULT TRUE,
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS healthos_caregiver_alerts (
    id VARCHAR(36) PRIMARY KEY,
    tenant_id VARCHAR(36) NOT NULL,
    patient_id VARCHAR(36) NOT NULL,
    alert_type VARCHAR(60) NOT NULL,
    severity VARCHAR(40) NOT NULL DEFAULT 'info',
    message_ciphertext TEXT NOT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'open',
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_healthos_users_tenant ON healthos_users(tenant_id);
CREATE INDEX IF NOT EXISTS idx_healthos_patient_tenant_user ON healthos_patients(tenant_id, user_id);
CREATE INDEX IF NOT EXISTS idx_healthos_report_patient_created ON healthos_medical_reports(patient_id, created_at);
CREATE INDEX IF NOT EXISTS idx_healthos_scribe_patient_created ON healthos_scribe_notes(patient_id, created_at);
CREATE INDEX IF NOT EXISTS idx_healthos_reminder_due ON healthos_reminders(tenant_id, status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_healthos_dose_missed ON healthos_dose_events(tenant_id, status, scheduled_at);
