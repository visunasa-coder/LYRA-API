from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HealthRole(StrEnum):
    ADMIN = "admin"
    DOCTOR = "doctor"
    PATIENT = "patient"
    CAREGIVER = "caregiver"


class HistoryKind(StrEnum):
    DIAGNOSIS = "diagnosis"
    ALLERGY = "allergy"
    MEDICATION = "medication"
    SURGERY = "surgery"
    REPORT = "report"
    NOTE = "note"


class UserCreate(BaseModel):
    tenant_name: str = Field(default="LYRA HealthOS", min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=8, max_length=256)
    full_name: str = Field(min_length=2, max_length=200)
    role: HealthRole = HealthRole.PATIENT

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        clean = value.strip().casefold()
        if "@" not in clean:
            raise ValueError("Email address is invalid.")
        return clean


class UserLogin(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().casefold()


class UserResponse(BaseModel):
    id: str
    tenant_id: str
    email: str
    full_name: str
    role: HealthRole
    active: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserResponse


class PatientCreate(BaseModel):
    user_id: str | None = None
    external_id: str | None = Field(default=None, max_length=120)
    demographics: dict[str, Any] = Field(default_factory=dict)


class PatientUpdate(BaseModel):
    demographics: dict[str, Any] = Field(default_factory=dict)


class PatientResponse(BaseModel):
    id: str
    tenant_id: str
    user_id: str | None
    external_id: str | None
    demographics: dict[str, Any]
    created_by: str
    created_at: datetime
    updated_at: datetime


class HistoryCreate(BaseModel):
    kind: HistoryKind
    title: str = Field(min_length=1, max_length=240)
    details: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime | None = None


class HistoryResponse(BaseModel):
    id: str
    patient_id: str
    kind: HistoryKind
    title: str
    details: dict[str, Any]
    occurred_at: datetime | None
    created_by: str
    created_at: datetime


class TimelineEvent(BaseModel):
    id: str
    event_type: str
    title: str
    occurred_at: datetime | None
    data: dict[str, Any]


class ReportValue(BaseModel):
    name: str
    value: float
    unit: str | None = None
    reference_low: float | None = None
    reference_high: float | None = None
    reference_unit: str | None = None
    status: str
    explanation: str


class ReportResponse(BaseModel):
    id: str
    patient_id: str | None
    filename: str | None
    content_type: str
    extracted_text: str
    values: list[ReportValue]
    patient_explanation: str
    doctor_summary: str
    created_at: datetime


class ScribeNoteResponse(BaseModel):
    id: str
    patient_id: str | None
    source_type: str
    transcript: str
    soap: dict[str, Any]
    summary: str
    created_by: str
    created_at: datetime


class TranslationConversationCreate(BaseModel):
    patient_id: str | None = None
    mode: Literal["doctor", "patient"] = "patient"
    source_lang: str = Field(default="auto", max_length=40)
    target_lang: str = Field(default="English", max_length=40)


class TranslationConversationResponse(BaseModel):
    id: str
    patient_id: str | None
    mode: str
    source_lang: str
    target_lang: str
    created_by: str
    created_at: datetime


class TranslationTurnCreate(BaseModel):
    text: str = Field(min_length=1, max_length=8_000)
    speaker_role: Literal["doctor", "patient", "caregiver"] = "patient"
    source_lang: str | None = Field(default=None, max_length=40)
    target_lang: str | None = Field(default=None, max_length=40)


class TranslationTurnResponse(BaseModel):
    id: str
    conversation_id: str
    speaker_role: str
    source_lang: str
    target_lang: str
    original: str
    translated: str
    provider: str
    created_at: datetime


class MedicationCreate(BaseModel):
    patient_id: str
    name: str = Field(min_length=1, max_length=200)
    dosage: str = Field(min_length=1, max_length=200)
    route: str | None = Field(default=None, max_length=80)
    schedule: dict[str, Any] = Field(default_factory=dict)
    start_date: datetime | None = None
    end_date: datetime | None = None


class MedicationResponse(BaseModel):
    id: str
    patient_id: str
    name: str
    dosage: str
    route: str | None
    schedule: dict[str, Any]
    active: bool
    interactions: list[dict[str, str]] = Field(default_factory=list)
    food_alerts: list[dict[str, str]] = Field(default_factory=list)
    created_at: datetime


class DoseEventCreate(BaseModel):
    scheduled_at: datetime
    status: Literal["scheduled", "taken", "missed"] = "scheduled"
    taken_at: datetime | None = None


class DoseEventResponse(BaseModel):
    id: str
    medication_id: str
    patient_id: str
    scheduled_at: datetime
    taken_at: datetime | None
    status: str
    created_at: datetime


class ReminderCreate(BaseModel):
    patient_id: str
    medication_id: str | None = None
    reminder_type: Literal["medication", "meal", "appointment", "food_alert"]
    scheduled_at: datetime
    message: str = Field(min_length=1, max_length=1_000)


class ReminderResponse(BaseModel):
    id: str
    patient_id: str
    medication_id: str | None
    reminder_type: str
    scheduled_at: datetime
    message: str
    status: str
    created_at: datetime


class DietPlanCreate(BaseModel):
    patient_id: str
    condition: Literal["diabetes", "hypertension", "obesity"]
    patient_context: dict[str, Any] = Field(default_factory=dict)


class DietPlanResponse(BaseModel):
    id: str
    patient_id: str
    condition: str
    plan: dict[str, Any]
    nutrition: dict[str, Any]
    created_at: datetime


class TelemedicineCreate(BaseModel):
    patient_id: str
    doctor_user_id: str | None = None
    scheduled_at: datetime | None = None
    report_ids: list[str] = Field(default_factory=list, max_length=50)


class TelemedicineNoteUpdate(BaseModel):
    notes: str = Field(default="", max_length=20_000)
    status: str | None = Field(default=None, max_length=40)


class TelemedicineResponse(BaseModel):
    id: str
    patient_id: str
    doctor_user_id: str | None
    scheduled_at: datetime | None
    status: str
    video_room_id: str
    access_token: str | None = None
    report_ids: list[str]
    notes: str
    created_at: datetime


class CaregiverCreate(BaseModel):
    patient_id: str
    name: str = Field(min_length=1, max_length=200)
    relationship: str = Field(min_length=1, max_length=80)
    phone: str | None = Field(default=None, max_length=80)
    email: str | None = Field(default=None, max_length=320)
    notify_medication: bool = True
    notify_appointments: bool = True


class CaregiverResponse(BaseModel):
    id: str
    patient_id: str
    name: str
    relationship: str
    phone: str | None
    email: str | None
    notify_medication: bool
    notify_appointments: bool
    created_at: datetime


class CaregiverAlertCreate(BaseModel):
    patient_id: str
    alert_type: Literal["missed_medication", "missed_appointment", "emergency", "summary"]
    severity: Literal["info", "warning", "urgent"] = "info"
    message: str = Field(min_length=1, max_length=2_000)


class CaregiverAlertResponse(BaseModel):
    id: str
    patient_id: str
    alert_type: str
    severity: str
    message: str
    status: str
    created_at: datetime


class ConsentCreate(BaseModel):
    patient_id: str
    granted_to_user_id: str | None = None
    granted_to_email: str | None = Field(default=None, max_length=320)
    scope: str = Field(default="summary:read", max_length=80)
    expires_at: datetime | None = None


class ConsentResponse(BaseModel):
    id: str
    patient_id: str
    granted_to_user_id: str | None
    granted_to_email: str | None
    scope: str
    status: str
    expires_at: datetime | None
    created_at: datetime


class HealthOSCapabilities(BaseModel):
    modules: list[str]
    supported_languages: list[str]
    security: dict[str, Any]
    phase_status: dict[str, str]

