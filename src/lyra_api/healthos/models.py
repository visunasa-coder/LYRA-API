from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def uuid_string() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class HealthOSBase(DeclarativeBase):
    pass


class HealthUser(HealthOSBase):
    __tablename__ = "healthos_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(40), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
    )


class ConsentRecord(HealthOSBase):
    __tablename__ = "healthos_consents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("healthos_patients.id", ondelete="CASCADE"),
        index=True,
    )
    granted_to_user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    granted_to_email: Mapped[str | None] = mapped_column(String(320), index=True)
    scope: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(40), default="active")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PatientProfile(HealthOSBase):
    __tablename__ = "healthos_patients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    external_id: Mapped[str | None] = mapped_column(String(120), index=True)
    demographics_ciphertext: Mapped[str] = mapped_column(Text)
    search_tokens: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
    )

    history_items: Mapped[list[PatientHistoryItem]] = relationship(
        back_populates="patient",
        cascade="all, delete-orphan",
    )


class PatientHistoryItem(HealthOSBase):
    __tablename__ = "healthos_patient_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("healthos_patients.id", ondelete="CASCADE"),
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(240))
    details_ciphertext: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    patient: Mapped[PatientProfile] = relationship(back_populates="history_items")


class MedicalReport(HealthOSBase):
    __tablename__ = "healthos_medical_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str | None] = mapped_column(String(36), index=True)
    uploaded_by: Mapped[str] = mapped_column(String(36), index=True)
    filename: Mapped[str | None] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(120), default="text/plain")
    status: Mapped[str] = mapped_column(String(40), default="interpreted")
    extracted_text_ciphertext: Mapped[str] = mapped_column(Text)
    values_ciphertext: Mapped[str] = mapped_column(Text)
    patient_explanation_ciphertext: Mapped[str] = mapped_column(Text)
    doctor_summary_ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ScribeNote(HealthOSBase):
    __tablename__ = "healthos_scribe_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    source_type: Mapped[str] = mapped_column(String(40))
    transcript_ciphertext: Mapped[str] = mapped_column(Text)
    soap_ciphertext: Mapped[str] = mapped_column(Text)
    summary_ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class TranslationConversation(HealthOSBase):
    __tablename__ = "healthos_translation_conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    mode: Mapped[str] = mapped_column(String(40), default="patient")
    source_lang: Mapped[str] = mapped_column(String(40), default="auto")
    target_lang: Mapped[str] = mapped_column(String(40), default="English")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    turns: Mapped[list[TranslationTurn]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )


class TranslationTurn(HealthOSBase):
    __tablename__ = "healthos_translation_turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("healthos_translation_conversations.id", ondelete="CASCADE"),
        index=True,
    )
    speaker_role: Mapped[str] = mapped_column(String(40), default="patient")
    source_lang: Mapped[str] = mapped_column(String(40))
    target_lang: Mapped[str] = mapped_column(String(40))
    original_ciphertext: Mapped[str] = mapped_column(Text)
    translated_ciphertext: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    conversation: Mapped[TranslationConversation] = relationship(back_populates="turns")


class Medication(HealthOSBase):
    __tablename__ = "healthos_medications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    name_ciphertext: Mapped[str] = mapped_column(Text)
    dosage_ciphertext: Mapped[str] = mapped_column(Text)
    route: Mapped[str | None] = mapped_column(String(80))
    schedule_ciphertext: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DoseEvent(HealthOSBase):
    __tablename__ = "healthos_dose_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    medication_id: Mapped[str] = mapped_column(String(36), index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), default="scheduled", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Reminder(HealthOSBase):
    __tablename__ = "healthos_reminders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    medication_id: Mapped[str | None] = mapped_column(String(36), index=True)
    reminder_type: Mapped[str] = mapped_column(String(40), index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    message_ciphertext: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="scheduled", index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DietPlan(HealthOSBase):
    __tablename__ = "healthos_diet_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    condition: Mapped[str] = mapped_column(String(80), index=True)
    plan_ciphertext: Mapped[str] = mapped_column(Text)
    nutrition_ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class TelemedicineSession(HealthOSBase):
    __tablename__ = "healthos_telemedicine_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    doctor_user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(40), default="scheduled", index=True)
    video_room_id: Mapped[str] = mapped_column(String(120), unique=True)
    access_token_hash: Mapped[str] = mapped_column(String(128))
    report_ids_ciphertext: Mapped[str] = mapped_column(Text)
    notes_ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CaregiverContact(HealthOSBase):
    __tablename__ = "healthos_caregiver_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    name_ciphertext: Mapped[str] = mapped_column(Text)
    relationship: Mapped[str] = mapped_column(String(80))
    phone_ciphertext: Mapped[str | None] = mapped_column(Text)
    email_ciphertext: Mapped[str | None] = mapped_column(Text)
    notify_medication: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_appointments: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CaregiverAlert(HealthOSBase):
    __tablename__ = "healthos_caregiver_alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    alert_type: Mapped[str] = mapped_column(String(60), index=True)
    severity: Mapped[str] = mapped_column(String(40), default="info")
    message_ciphertext: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    created_by: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


Index("idx_healthos_patient_tenant_user", PatientProfile.tenant_id, PatientProfile.user_id)
Index("idx_healthos_report_patient_created", MedicalReport.patient_id, MedicalReport.created_at)
Index("idx_healthos_scribe_patient_created", ScribeNote.patient_id, ScribeNote.created_at)
Index("idx_healthos_reminder_due", Reminder.tenant_id, Reminder.status, Reminder.scheduled_at)
Index("idx_healthos_dose_missed", DoseEvent.tenant_id, DoseEvent.status, DoseEvent.scheduled_at)

