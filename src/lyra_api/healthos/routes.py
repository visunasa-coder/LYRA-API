from __future__ import annotations

import json
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Any

import jwt
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from lyra_api.healthos.clinical import (
    SUPPORTED_LANGUAGES,
    build_soap_note,
    consultation_summary,
    doctor_report_summary,
    extract_text_from_upload,
    food_alert_for_medication,
    interaction_alerts,
    make_simple_pdf,
    parse_report_values,
    patient_report_explanation,
    personalized_diet,
    nutrition_targets,
)
from lyra_api.healthos.database import session_scope
from lyra_api.healthos.models import (
    CaregiverAlert,
    CaregiverContact,
    ConsentRecord,
    DietPlan,
    DoseEvent,
    HealthUser,
    MedicalReport,
    Medication,
    PatientHistoryItem,
    PatientProfile,
    Reminder,
    ScribeNote,
    TelemedicineSession,
    TranslationConversation,
    TranslationTurn,
)
from lyra_api.healthos.schemas import (
    AuthResponse,
    CaregiverAlertCreate,
    CaregiverAlertResponse,
    CaregiverCreate,
    CaregiverResponse,
    ConsentCreate,
    ConsentResponse,
    DietPlanCreate,
    DietPlanResponse,
    DoseEventCreate,
    DoseEventResponse,
    HealthOSCapabilities,
    HealthRole,
    HistoryCreate,
    HistoryKind,
    HistoryResponse,
    MedicationCreate,
    MedicationResponse,
    PatientCreate,
    PatientResponse,
    PatientUpdate,
    ReminderCreate,
    ReminderResponse,
    ReportResponse,
    ScribeNoteResponse,
    TelemedicineCreate,
    TelemedicineNoteUpdate,
    TelemedicineResponse,
    TimelineEvent,
    TranslationConversationCreate,
    TranslationConversationResponse,
    TranslationTurnCreate,
    TranslationTurnResponse,
    UserCreate,
    UserLogin,
    UserResponse,
)
from lyra_api.healthos.security import (
    HealthDataCipher,
    hash_password,
    hash_session_token,
    verify_password,
)
from lyra_api.providers.base import ProviderRequest
from lyra_api.schemas import ChatMessage, ChatRole
from lyra_api.security import constant_time_equal


router = APIRouter(prefix="/v1/healthos", tags=["healthos"])
bearer = HTTPBearer(auto_error=False)


def get_health_session(request: Request) -> Iterator[Session]:
    with session_scope(request.app.state.healthos_sessionmaker) as session:
        yield session


def get_cipher(request: Request) -> HealthDataCipher:
    return request.app.state.healthos_cipher


def _rate_limit_identity(request: Request, identity: str) -> None:
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is not None and not limiter.allow(f"healthos:{identity}"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded.",
            headers={"Retry-After": "60"},
        )
    session_limiter = getattr(request.app.state, "session_rate_limiter", None)
    if session_limiter is not None and not session_limiter.allow(
        f"healthos:{identity}"
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Session rate limit exceeded.",
            headers={"Retry-After": "60"},
        )


def _client_host(request: Request) -> str:
    return request.client.host if request.client else "unknown-client"


def _bootstrap_allows_role(request: Request, token: str | None) -> bool:
    expected = request.app.state.settings.bootstrap_admin_token
    if expected is None or not token:
        return False
    return constant_time_equal(token, expected.get_secret_value())


def _admin_approver_from_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
    session: Session,
) -> HealthUser | None:
    if credentials is None or credentials.scheme.casefold() != "bearer":
        return None
    try:
        payload = request.app.state.healthos_jwt.decode(credentials.credentials)
    except jwt.PyJWTError:
        return None
    user = session.get(HealthUser, payload.sub)
    if (
        user is None
        or not user.active
        or user.tenant_id != payload.tenant_id
        or user.role != HealthRole.ADMIN.value
    ):
        return None
    _rate_limit_identity(request, f"user:{user.id}")
    return user


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[Session, Depends(get_health_session)],
) -> HealthUser:
    if credentials is None or credentials.scheme.casefold() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing HealthOS bearer token.",
        )
    try:
        payload = request.app.state.healthos_jwt.decode(credentials.credentials)
    except jwt.PyJWTError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired HealthOS bearer token.",
        ) from error

    user = session.get(HealthUser, payload.sub)
    if user is None or not user.active or user.tenant_id != payload.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="HealthOS user is inactive or no longer exists.",
        )
    _rate_limit_identity(request, f"user:{user.id}")
    return user


def require_roles(*roles: HealthRole):
    def dependency(user: Annotated[HealthUser, Depends(current_user)]) -> HealthUser:
        if user.role not in {role.value for role in roles}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient HealthOS role.",
            )
        return user

    return dependency


def _audit(
    request: Request,
    user: HealthUser | None,
    *,
    event_type: str,
    resource: str,
    decision: str = "allowed",
    details: dict[str, Any] | None = None,
) -> None:
    request.app.state.database.insert_audit_event(
        tenant_id=user.tenant_id if user else None,
        actor_key_id=user.id if user else None,
        event_type=event_type,
        resource=resource,
        decision=decision,
        request_id=request.state.request_id,
        details=details or {},
    )


def _user_response(user: HealthUser) -> UserResponse:
    return UserResponse(
        id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        role=HealthRole(user.role),
        active=user.active,
        created_at=user.created_at,
    )


def _patient_response(patient: PatientProfile, cipher: HealthDataCipher) -> PatientResponse:
    return PatientResponse(
        id=patient.id,
        tenant_id=patient.tenant_id,
        user_id=patient.user_id,
        external_id=patient.external_id,
        demographics=cipher.decrypt_json(patient.demographics_ciphertext, {}),
        created_by=patient.created_by,
        created_at=patient.created_at,
        updated_at=patient.updated_at,
    )


def _history_response(item: PatientHistoryItem, cipher: HealthDataCipher) -> HistoryResponse:
    return HistoryResponse(
        id=item.id,
        patient_id=item.patient_id,
        kind=HistoryKind(item.kind),
        title=item.title,
        details=cipher.decrypt_json(item.details_ciphertext, {}),
        occurred_at=item.occurred_at,
        created_by=item.created_by,
        created_at=item.created_at,
    )


def _report_response(report: MedicalReport, cipher: HealthDataCipher) -> ReportResponse:
    return ReportResponse(
        id=report.id,
        patient_id=report.patient_id,
        filename=report.filename,
        content_type=report.content_type,
        extracted_text=cipher.decrypt_text(report.extracted_text_ciphertext),
        values=cipher.decrypt_json(report.values_ciphertext, []),
        patient_explanation=cipher.decrypt_text(report.patient_explanation_ciphertext),
        doctor_summary=cipher.decrypt_text(report.doctor_summary_ciphertext),
        created_at=report.created_at,
    )


def _scribe_response(note: ScribeNote, cipher: HealthDataCipher) -> ScribeNoteResponse:
    return ScribeNoteResponse(
        id=note.id,
        patient_id=note.patient_id,
        source_type=note.source_type,
        transcript=cipher.decrypt_text(note.transcript_ciphertext),
        soap=cipher.decrypt_json(note.soap_ciphertext, {}),
        summary=cipher.decrypt_text(note.summary_ciphertext),
        created_by=note.created_by,
        created_at=note.created_at,
    )


def _conversation_response(item: TranslationConversation) -> TranslationConversationResponse:
    return TranslationConversationResponse(
        id=item.id,
        patient_id=item.patient_id,
        mode=item.mode,
        source_lang=item.source_lang,
        target_lang=item.target_lang,
        created_by=item.created_by,
        created_at=item.created_at,
    )


def _turn_response(item: TranslationTurn, cipher: HealthDataCipher) -> TranslationTurnResponse:
    return TranslationTurnResponse(
        id=item.id,
        conversation_id=item.conversation_id,
        speaker_role=item.speaker_role,
        source_lang=item.source_lang,
        target_lang=item.target_lang,
        original=cipher.decrypt_text(item.original_ciphertext),
        translated=cipher.decrypt_text(item.translated_ciphertext),
        provider=item.provider,
        created_at=item.created_at,
    )


def _medication_response(
    item: Medication,
    cipher: HealthDataCipher,
    *,
    interactions: list[dict[str, str]] | None = None,
) -> MedicationResponse:
    name = cipher.decrypt_text(item.name_ciphertext)
    return MedicationResponse(
        id=item.id,
        patient_id=item.patient_id,
        name=name,
        dosage=cipher.decrypt_text(item.dosage_ciphertext),
        route=item.route,
        schedule=cipher.decrypt_json(item.schedule_ciphertext, {}),
        active=item.active,
        interactions=interactions or [],
        food_alerts=food_alert_for_medication(name),
        created_at=item.created_at,
    )


def _reminder_response(item: Reminder, cipher: HealthDataCipher) -> ReminderResponse:
    return ReminderResponse(
        id=item.id,
        patient_id=item.patient_id,
        medication_id=item.medication_id,
        reminder_type=item.reminder_type,
        scheduled_at=item.scheduled_at,
        message=cipher.decrypt_text(item.message_ciphertext),
        status=item.status,
        created_at=item.created_at,
    )


def _diet_response(item: DietPlan, cipher: HealthDataCipher) -> DietPlanResponse:
    return DietPlanResponse(
        id=item.id,
        patient_id=item.patient_id,
        condition=item.condition,
        plan=cipher.decrypt_json(item.plan_ciphertext, {}),
        nutrition=cipher.decrypt_json(item.nutrition_ciphertext, {}),
        created_at=item.created_at,
    )


def _telemedicine_response(
    item: TelemedicineSession,
    cipher: HealthDataCipher,
    *,
    access_token: str | None = None,
) -> TelemedicineResponse:
    return TelemedicineResponse(
        id=item.id,
        patient_id=item.patient_id,
        doctor_user_id=item.doctor_user_id,
        scheduled_at=item.scheduled_at,
        status=item.status,
        video_room_id=item.video_room_id,
        access_token=access_token,
        report_ids=cipher.decrypt_json(item.report_ids_ciphertext, []),
        notes=cipher.decrypt_text(item.notes_ciphertext),
        created_at=item.created_at,
    )


def _caregiver_response(item: CaregiverContact, cipher: HealthDataCipher) -> CaregiverResponse:
    return CaregiverResponse(
        id=item.id,
        patient_id=item.patient_id,
        name=cipher.decrypt_text(item.name_ciphertext),
        relationship=item.relationship,
        phone=cipher.decrypt_text(item.phone_ciphertext) if item.phone_ciphertext else None,
        email=cipher.decrypt_text(item.email_ciphertext) if item.email_ciphertext else None,
        notify_medication=item.notify_medication,
        notify_appointments=item.notify_appointments,
        created_at=item.created_at,
    )


def _alert_response(item: CaregiverAlert, cipher: HealthDataCipher) -> CaregiverAlertResponse:
    return CaregiverAlertResponse(
        id=item.id,
        patient_id=item.patient_id,
        alert_type=item.alert_type,
        severity=item.severity,
        message=cipher.decrypt_text(item.message_ciphertext),
        status=item.status,
        created_at=item.created_at,
    )


def _consent_response(item: ConsentRecord) -> ConsentResponse:
    return ConsentResponse(
        id=item.id,
        patient_id=item.patient_id,
        granted_to_user_id=item.granted_to_user_id,
        granted_to_email=item.granted_to_email,
        scope=item.scope,
        status=item.status,
        expires_at=item.expires_at,
        created_at=item.created_at,
    )


def _ensure_patient_access(
    session: Session,
    user: HealthUser,
    patient_id: str,
    *,
    write: bool = False,
) -> PatientProfile:
    patient = session.get(PatientProfile, patient_id)
    if patient is None or patient.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Patient not found.")
    if user.role in {HealthRole.ADMIN.value, HealthRole.DOCTOR.value}:
        return patient
    if user.role == HealthRole.PATIENT.value and patient.user_id == user.id:
        return patient
    if not write and user.role == HealthRole.CAREGIVER.value:
        now = datetime.now(UTC)
        consent = session.scalars(
            select(ConsentRecord).where(
                ConsentRecord.tenant_id == user.tenant_id,
                ConsentRecord.patient_id == patient_id,
                ConsentRecord.status == "active",
                (ConsentRecord.granted_to_user_id == user.id)
                | (ConsentRecord.granted_to_email == user.email),
            )
        ).first()
        if consent and (consent.expires_at is None or consent.expires_at > now):
            return patient
    raise HTTPException(status_code=403, detail="Patient access denied.")


def _require_patient_write(session: Session, user: HealthUser, patient_id: str) -> PatientProfile:
    return _ensure_patient_access(session, user, patient_id, write=True)


def _ensure_creator_or_admin(user: HealthUser, creator_user_id: str) -> None:
    if user.role == HealthRole.ADMIN.value or creator_user_id == user.id:
        return
    raise HTTPException(status_code=403, detail="Resource access denied.")


def _ensure_report_access(
    session: Session,
    user: HealthUser,
    report: MedicalReport,
) -> None:
    if report.patient_id:
        _ensure_patient_access(session, user, report.patient_id)
    else:
        _ensure_creator_or_admin(user, report.uploaded_by)


def _ensure_scribe_access(
    session: Session,
    user: HealthUser,
    note: ScribeNote,
) -> None:
    if note.patient_id:
        _ensure_patient_access(session, user, note.patient_id)
    else:
        _ensure_creator_or_admin(user, note.created_by)


def _ensure_conversation_access(
    session: Session,
    user: HealthUser,
    conversation: TranslationConversation,
) -> None:
    if conversation.patient_id:
        _ensure_patient_access(session, user, conversation.patient_id)
    else:
        _ensure_creator_or_admin(user, conversation.created_by)


def _active_medication_names(
    session: Session,
    cipher: HealthDataCipher,
    tenant_id: str,
    patient_id: str,
    *,
    exclude_id: str | None = None,
) -> list[str]:
    rows = session.scalars(
        select(Medication).where(
            Medication.tenant_id == tenant_id,
            Medication.patient_id == patient_id,
            Medication.active.is_(True),
        )
    ).all()
    names: list[str] = []
    for row in rows:
        if row.id == exclude_id:
            continue
        names.append(cipher.decrypt_text(row.name_ciphertext))
    return names


async def _medical_translate(
    request: Request,
    *,
    text: str,
    source_lang: str,
    target_lang: str,
    mode: str,
) -> tuple[str, str]:
    instruction = (
        "You are LYRA HealthOS medical translator. Translate accurately, preserve "
        "clinical meaning, and return only the translated text. In doctor mode "
        "preserve clinical terms. In patient mode use plain patient-friendly wording."
    )
    try:
        result = await request.app.state.providers.complete(
            ProviderRequest(
                messages=[
                    ChatMessage(role=ChatRole.SYSTEM, content=instruction),
                    ChatMessage(
                        role=ChatRole.USER,
                        content=(
                            f"Mode: {mode}\nSource language: {source_lang}\n"
                            f"Target language: {target_lang}\nText:\n{text}"
                        ),
                    ),
                ],
                model=None,
                temperature=0.1,
                max_tokens=800,
            ),
            provider_order=["gemini", "openai", "ollama"],
        )
        translated = result.content.strip()
        if translated:
            return translated, result.provider or "unknown"
    except Exception:
        pass
    return f"[{target_lang} medical translation fallback] {text}", "deterministic-fallback"


@router.get("/capabilities", response_model=HealthOSCapabilities)
async def capabilities() -> HealthOSCapabilities:
    return HealthOSCapabilities(
        modules=[
            "medical_report_interpreter",
            "patient_history",
            "medical_scribe",
            "medical_translator",
            "medication_management",
            "reminders",
            "dietetics",
            "telemedicine",
            "caregiver_portal",
        ],
        supported_languages=sorted(SUPPORTED_LANGUAGES),
        security={
            "authentication": "JWT bearer tokens",
            "authorization": "role-based access control",
            "encryption": "Fernet-encrypted medical payloads with HMAC search tokens",
            "audit_logging": "tenant-scoped audit events",
            "rate_limiting": "inherited LYRA request rate limiting",
        },
        phase_status={
            "phase_1": "implemented",
            "phase_2": "implemented",
            "phase_3": "implemented",
        },
    )


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: UserCreate,
    request: Request,
    session: Annotated[Session, Depends(get_health_session)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    bootstrap_token: Annotated[
        str | None,
        Header(alias="X-LYRA-Bootstrap-Token"),
    ] = None,
) -> AuthResponse:
    existing = session.scalars(
        select(HealthUser).where(HealthUser.email == payload.email)
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="HealthOS user already exists.")

    admin_approver = _admin_approver_from_token(request, credentials, session)
    bootstrap_approved = _bootstrap_allows_role(request, bootstrap_token)
    role = HealthRole.PATIENT.value
    if admin_approver is not None or bootstrap_approved:
        role = payload.role.value

    tenant_id = (
        admin_approver.tenant_id
        if admin_approver is not None
        else request.app.state.database.get_or_create_tenant(payload.tenant_name)
    )
    user = HealthUser(
        tenant_id=tenant_id,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=role,
        full_name=payload.full_name.strip(),
    )
    session.add(user)
    session.flush()
    token = request.app.state.healthos_jwt.issue_access_token(user)
    _audit(
        request,
        user,
        event_type="healthos.auth.registered",
        resource=f"healthos/user/{user.id}",
        details={
            "role": user.role,
            "requested_role": payload.role.value,
            "approved_by_admin": admin_approver.id if admin_approver else None,
            "approved_by_bootstrap": bootstrap_approved,
        },
    )
    return AuthResponse(access_token=token, user=_user_response(user))


@router.post("/auth/login", response_model=AuthResponse)
async def login_user(
    payload: UserLogin,
    request: Request,
    session: Annotated[Session, Depends(get_health_session)],
) -> AuthResponse:
    _rate_limit_identity(
        request,
        f"login:{payload.email}:{_client_host(request)}",
    )
    user = session.scalars(
        select(HealthUser).where(HealthUser.email == payload.email)
    ).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        _audit(
            request,
            None,
            event_type="healthos.auth.failed",
            resource="healthos/auth/login",
            decision="denied",
            details={"email": payload.email},
        )
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.active:
        raise HTTPException(status_code=403, detail="HealthOS user is inactive.")
    token = request.app.state.healthos_jwt.issue_access_token(user)
    _audit(
        request,
        user,
        event_type="healthos.auth.logged_in",
        resource=f"healthos/user/{user.id}",
    )
    return AuthResponse(access_token=token, user=_user_response(user))


@router.get("/auth/me", response_model=UserResponse)
async def me(user: Annotated[HealthUser, Depends(current_user)]) -> UserResponse:
    return _user_response(user)


@router.post("/patients", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient(
    payload: PatientCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> PatientResponse:
    if user.role == HealthRole.CAREGIVER.value:
        raise HTTPException(status_code=403, detail="Caregivers cannot create patient records.")
    patient_user_id = payload.user_id
    if user.role == HealthRole.PATIENT.value:
        patient_user_id = user.id
    demographics = dict(payload.demographics)
    patient = PatientProfile(
        tenant_id=user.tenant_id,
        user_id=patient_user_id,
        external_id=payload.external_id,
        demographics_ciphertext=cipher.encrypt_json(demographics),
        search_tokens=cipher.search_tokens(demographics, payload.external_id),
        created_by=user.id,
    )
    session.add(patient)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.patient.created",
        resource=f"healthos/patient/{patient.id}",
        details={"has_user": bool(patient.user_id)},
    )
    return _patient_response(patient, cipher)


@router.get("/patients", response_model=list[PatientResponse])
async def list_patients(
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
    query: str = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[PatientResponse]:
    statement = select(PatientProfile).where(PatientProfile.tenant_id == user.tenant_id)
    if user.role == HealthRole.PATIENT.value:
        statement = statement.where(PatientProfile.user_id == user.id)
    patients = session.scalars(statement.order_by(PatientProfile.updated_at.desc()).limit(limit)).all()
    filtered: list[PatientProfile] = []
    for patient in patients:
        try:
            _ensure_patient_access(session, user, patient.id)
        except HTTPException:
            continue
        if cipher.has_search_match(patient.search_tokens, query) or not query.strip():
            filtered.append(patient)
    return [_patient_response(patient, cipher) for patient in filtered[:limit]]


@router.get("/patients/{patient_id}", response_model=PatientResponse)
async def get_patient(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> PatientResponse:
    patient = _ensure_patient_access(session, user, patient_id)
    return _patient_response(patient, cipher)


@router.put("/patients/{patient_id}", response_model=PatientResponse)
async def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> PatientResponse:
    patient = _require_patient_write(session, user, patient_id)
    patient.demographics_ciphertext = cipher.encrypt_json(payload.demographics)
    patient.search_tokens = cipher.search_tokens(payload.demographics, patient.external_id)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.patient.updated",
        resource=f"healthos/patient/{patient.id}",
    )
    return _patient_response(patient, cipher)


@router.post(
    "/patients/{patient_id}/history",
    response_model=HistoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_history_item(
    patient_id: str,
    payload: HistoryCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> HistoryResponse:
    _require_patient_write(session, user, patient_id)
    item = PatientHistoryItem(
        tenant_id=user.tenant_id,
        patient_id=patient_id,
        kind=payload.kind.value,
        title=payload.title,
        details_ciphertext=cipher.encrypt_json(payload.details),
        occurred_at=payload.occurred_at,
        created_by=user.id,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.history.created",
        resource=f"healthos/patient/{patient_id}/history/{item.id}",
        details={"kind": item.kind},
    )
    return _history_response(item, cipher)


@router.get("/patients/{patient_id}/history", response_model=list[HistoryResponse])
async def list_history(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[HistoryResponse]:
    _ensure_patient_access(session, user, patient_id)
    rows = session.scalars(
        select(PatientHistoryItem)
        .where(
            PatientHistoryItem.tenant_id == user.tenant_id,
            PatientHistoryItem.patient_id == patient_id,
        )
        .order_by(PatientHistoryItem.occurred_at.desc().nullslast(), PatientHistoryItem.created_at.desc())
    ).all()
    return [_history_response(item, cipher) for item in rows]


@router.get("/patients/{patient_id}/timeline", response_model=list[TimelineEvent])
async def patient_timeline(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[TimelineEvent]:
    patient = _ensure_patient_access(session, user, patient_id)
    events: list[TimelineEvent] = []
    seen_resources: set[tuple[str, str]] = set()

    def add_event(event: TimelineEvent, resource_key: tuple[str, str] | None = None) -> None:
        if resource_key:
            if resource_key in seen_resources:
                return
            seen_resources.add(resource_key)
        events.append(event)

    add_event(
        TimelineEvent(
            id=patient.id,
            event_type="patient_created",
            title="Patient record created",
            occurred_at=patient.created_at,
            data={
                "patient_id": patient.id,
                "external_id": patient.external_id,
                "has_user": bool(patient.user_id),
            },
        ),
        ("patient", patient.id),
    )

    history = session.scalars(
        select(PatientHistoryItem).where(
            PatientHistoryItem.tenant_id == user.tenant_id,
            PatientHistoryItem.patient_id == patient_id,
        )
    ).all()
    for item in history:
        data = cipher.decrypt_json(item.details_ciphertext, {})
        event_type = item.kind
        resource_key: tuple[str, str] | None = None
        if item.kind == HistoryKind.REPORT.value and data.get("report_id"):
            resource_key = ("report", str(data["report_id"]))
        elif item.kind == HistoryKind.NOTE.value and data.get("scribe_note_id"):
            event_type = "scribe_note"
            resource_key = ("scribe_note", str(data["scribe_note_id"]))
        elif item.kind == HistoryKind.MEDICATION.value and data.get("medication_id"):
            resource_key = ("medication", str(data["medication_id"]))
        add_event(
            TimelineEvent(
                id=item.id,
                event_type=event_type,
                title=item.title,
                occurred_at=item.occurred_at or item.created_at,
                data=data,
            ),
            resource_key,
        )
    reports = session.scalars(
        select(MedicalReport).where(
            MedicalReport.tenant_id == user.tenant_id,
            MedicalReport.patient_id == patient_id,
        )
    ).all()
    for report in reports:
        add_event(
            TimelineEvent(
                id=report.id,
                event_type="report",
                title=report.filename or "Medical report",
                occurred_at=report.created_at,
                data={"values": cipher.decrypt_json(report.values_ciphertext, [])},
            ),
            ("report", report.id),
        )
    notes = session.scalars(
        select(ScribeNote).where(
            ScribeNote.tenant_id == user.tenant_id,
            ScribeNote.patient_id == patient_id,
        )
    ).all()
    for note in notes:
        add_event(
            TimelineEvent(
                id=note.id,
                event_type="scribe_note",
                title="Consultation note",
                occurred_at=note.created_at,
                data={"summary": cipher.decrypt_text(note.summary_ciphertext)},
            ),
            ("scribe_note", note.id),
        )
    medications = session.scalars(
        select(Medication).where(
            Medication.tenant_id == user.tenant_id,
            Medication.patient_id == patient_id,
        )
    ).all()
    for medication in medications:
        name = cipher.decrypt_text(medication.name_ciphertext)
        add_event(
            TimelineEvent(
                id=medication.id,
                event_type="medication",
                title=f"Medication: {name}",
                occurred_at=medication.created_at,
                data={
                    "medication_id": medication.id,
                    "name": name,
                    "dosage": cipher.decrypt_text(medication.dosage_ciphertext),
                    "active": medication.active,
                },
            ),
            ("medication", medication.id),
        )
    reminders = session.scalars(
        select(Reminder).where(
            Reminder.tenant_id == user.tenant_id,
            Reminder.patient_id == patient_id,
        )
    ).all()
    for reminder in reminders:
        event_type = (
            "medication_reminder"
            if reminder.reminder_type == "medication"
            else "reminder"
        )
        add_event(
            TimelineEvent(
                id=reminder.id,
                event_type=event_type,
                title=f"{reminder.reminder_type.replace('_', ' ').title()} reminder",
                occurred_at=reminder.scheduled_at or reminder.created_at,
                data={
                    "reminder_id": reminder.id,
                    "medication_id": reminder.medication_id,
                    "reminder_type": reminder.reminder_type,
                    "message": cipher.decrypt_text(reminder.message_ciphertext),
                    "status": reminder.status,
                },
            ),
            ("reminder", reminder.id),
        )
    diet_plans = session.scalars(
        select(DietPlan).where(
            DietPlan.tenant_id == user.tenant_id,
            DietPlan.patient_id == patient_id,
        )
    ).all()
    for diet_plan in diet_plans:
        nutrition = cipher.decrypt_json(diet_plan.nutrition_ciphertext, {})
        add_event(
            TimelineEvent(
                id=diet_plan.id,
                event_type="diet_plan",
                title=f"Diet plan: {diet_plan.condition}",
                occurred_at=diet_plan.created_at,
                data={
                    "diet_plan_id": diet_plan.id,
                    "condition": diet_plan.condition,
                    "nutrition_targets": nutrition.get("targets", {}),
                },
            ),
            ("diet_plan", diet_plan.id),
        )
    telemedicine_sessions = session.scalars(
        select(TelemedicineSession).where(
            TelemedicineSession.tenant_id == user.tenant_id,
            TelemedicineSession.patient_id == patient_id,
        )
    ).all()
    for telemedicine in telemedicine_sessions:
        add_event(
            TimelineEvent(
                id=telemedicine.id,
                event_type="telemedicine_session",
                title="Telemedicine session scheduled",
                occurred_at=telemedicine.scheduled_at or telemedicine.created_at,
                data={
                    "telemedicine_session_id": telemedicine.id,
                    "status": telemedicine.status,
                    "video_room_id": telemedicine.video_room_id,
                    "report_ids": cipher.decrypt_json(telemedicine.report_ids_ciphertext, []),
                },
            ),
            ("telemedicine_session", telemedicine.id),
        )
    caregivers = session.scalars(
        select(CaregiverContact).where(
            CaregiverContact.tenant_id == user.tenant_id,
            CaregiverContact.patient_id == patient_id,
        )
    ).all()
    for caregiver in caregivers:
        name = cipher.decrypt_text(caregiver.name_ciphertext)
        add_event(
            TimelineEvent(
                id=caregiver.id,
                event_type="caregiver",
                title=f"Caregiver added: {name}",
                occurred_at=caregiver.created_at,
                data={
                    "caregiver_id": caregiver.id,
                    "name": name,
                    "relationship": caregiver.relationship,
                    "notify_medication": caregiver.notify_medication,
                    "notify_appointments": caregiver.notify_appointments,
                },
            ),
            ("caregiver", caregiver.id),
        )
    oldest = datetime(1970, 1, 1)
    return sorted(
        events,
        key=lambda event: (event.occurred_at or oldest).timestamp(),
        reverse=True,
    )


@router.post("/reports/interpret", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def interpret_report(
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
    patient_id: Annotated[str | None, Form()] = None,
    report_text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> ReportResponse:
    if patient_id:
        _require_patient_write(session, user, patient_id)
    if not report_text and file is None:
        raise HTTPException(status_code=400, detail="Provide report_text or upload a file.")

    filename: str | None = None
    content_type = "text/plain"
    if file is not None:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded report is empty.")
        if len(content) > request.app.state.settings.max_document_characters:
            raise HTTPException(status_code=413, detail="Uploaded report exceeds configured size.")
        filename = file.filename
        content_type = file.content_type or "application/octet-stream"
        try:
            extracted_text = extract_text_from_upload(content, filename, content_type)
        except RuntimeError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    else:
        extracted_text = report_text or ""

    extracted_text = extracted_text.strip()
    if not extracted_text:
        raise HTTPException(status_code=422, detail="No readable text could be extracted.")
    values = parse_report_values(extracted_text)
    patient_text = patient_report_explanation(values)
    doctor_text = doctor_report_summary(values, extracted_text)
    report = MedicalReport(
        tenant_id=user.tenant_id,
        patient_id=patient_id,
        uploaded_by=user.id,
        filename=filename,
        content_type=content_type,
        extracted_text_ciphertext=cipher.encrypt_text(extracted_text),
        values_ciphertext=cipher.encrypt_json(values),
        patient_explanation_ciphertext=cipher.encrypt_text(patient_text),
        doctor_summary_ciphertext=cipher.encrypt_text(doctor_text),
    )
    session.add(report)
    session.flush()
    if patient_id:
        session.add(
            PatientHistoryItem(
                tenant_id=user.tenant_id,
                patient_id=patient_id,
                kind=HistoryKind.REPORT.value,
                title=filename or "Interpreted medical report",
                details_ciphertext=cipher.encrypt_json({"report_id": report.id, "abnormal_count": sum(1 for v in values if v["status"] in {"low", "high"})}),
                occurred_at=report.created_at,
                created_by=user.id,
            )
        )
    _audit(
        request,
        user,
        event_type="healthos.report.interpreted",
        resource=f"healthos/report/{report.id}",
        details={"patient_id": patient_id, "value_count": len(values)},
    )
    return _report_response(report, cipher)


@router.get("/reports/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> ReportResponse:
    report = session.get(MedicalReport, report_id)
    if report is None or report.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Report not found.")
    _ensure_report_access(session, user, report)
    return _report_response(report, cipher)


@router.post("/scribe/notes", response_model=ScribeNoteResponse, status_code=status.HTTP_201_CREATED)
async def create_scribe_note(
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
    patient_id: Annotated[str | None, Form()] = None,
    transcript_text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> ScribeNoteResponse:
    if patient_id:
        _require_patient_write(session, user, patient_id)
    if not transcript_text and file is None:
        raise HTTPException(status_code=400, detail="Provide transcript_text or upload a transcript/audio file.")
    source_type = "text"
    if file is not None:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded scribe source is empty.")
        content_type = file.content_type or ""
        if content_type.startswith("audio/"):
            from lyra_api.api.translate import _transcribe_audio_bytes
            from lyra_api.providers.stt import SPEECH_MODEL_NOT_CONFIGURED, SpeechModelNotConfigured

            try:
                stt = await _transcribe_audio_bytes(
                    request.app,
                    audio=content,
                    filename=file.filename,
                    content_type=content_type,
                    source_lang="auto",
                )
            except SpeechModelNotConfigured as error:
                raise HTTPException(status_code=503, detail=SPEECH_MODEL_NOT_CONFIGURED) from error
            transcript = stt.text
            source_type = "audio"
        else:
            try:
                transcript = extract_text_from_upload(content, file.filename, content_type)
            except RuntimeError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            source_type = "file"
    else:
        transcript = transcript_text or ""

    transcript = transcript.strip()
    if not transcript:
        raise HTTPException(status_code=422, detail="No consultation text could be extracted.")
    soap = build_soap_note(transcript)
    summary = consultation_summary(soap)
    note = ScribeNote(
        tenant_id=user.tenant_id,
        patient_id=patient_id,
        created_by=user.id,
        source_type=source_type,
        transcript_ciphertext=cipher.encrypt_text(transcript),
        soap_ciphertext=cipher.encrypt_json(soap),
        summary_ciphertext=cipher.encrypt_text(summary),
    )
    session.add(note)
    session.flush()
    if patient_id:
        session.add(
            PatientHistoryItem(
                tenant_id=user.tenant_id,
                patient_id=patient_id,
                kind=HistoryKind.NOTE.value,
                title="Consultation SOAP note",
                details_ciphertext=cipher.encrypt_json({"scribe_note_id": note.id, "summary": summary}),
                occurred_at=note.created_at,
                created_by=user.id,
            )
        )
    _audit(
        request,
        user,
        event_type="healthos.scribe.created",
        resource=f"healthos/scribe/{note.id}",
        details={"patient_id": patient_id, "source_type": source_type},
    )
    return _scribe_response(note, cipher)


@router.get("/scribe/notes/{note_id}", response_model=ScribeNoteResponse)
async def get_scribe_note(
    note_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> ScribeNoteResponse:
    note = session.get(ScribeNote, note_id)
    if note is None or note.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Scribe note not found.")
    _ensure_scribe_access(session, user, note)
    return _scribe_response(note, cipher)


@router.get("/scribe/notes/{note_id}/export.json")
async def export_scribe_json(
    note_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> Response:
    row = session.get(ScribeNote, note_id)
    if row is None or row.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Scribe note not found.")
    note = _scribe_response(row, cipher)
    _ensure_scribe_access(session, user, row)
    return Response(
        content=note.model_dump_json(indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="lyra-scribe-{note_id}.json"'},
    )


@router.get("/scribe/notes/{note_id}/export.pdf")
async def export_scribe_pdf(
    note_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> Response:
    row = session.get(ScribeNote, note_id)
    if row is None or row.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Scribe note not found.")
    _ensure_scribe_access(session, user, row)
    note = _scribe_response(row, cipher)
    soap_text = json.dumps(note.soap, indent=2)
    pdf = make_simple_pdf(
        "LYRA HealthOS SOAP Note",
        [
            ("Summary", note.summary),
            ("SOAP", soap_text),
            ("Transcript", note.transcript),
        ],
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="lyra-scribe-{note_id}.pdf"'},
    )


@router.post(
    "/translate/conversations",
    response_model=TranslationConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_translation_conversation(
    payload: TranslationConversationCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
) -> TranslationConversationResponse:
    if payload.patient_id:
        _ensure_patient_access(session, user, payload.patient_id)
    if payload.target_lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=422, detail="Unsupported target language.")
    item = TranslationConversation(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        created_by=user.id,
        mode=payload.mode,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.translate.conversation_created",
        resource=f"healthos/translate/{item.id}",
        details={"mode": item.mode, "target_lang": item.target_lang},
    )
    return _conversation_response(item)


@router.post(
    "/translate/conversations/{conversation_id}/turns",
    response_model=TranslationTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_translation_turn(
    conversation_id: str,
    payload: TranslationTurnCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> TranslationTurnResponse:
    conversation = session.get(TranslationConversation, conversation_id)
    if conversation is None or conversation.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Translation conversation not found.")
    _ensure_conversation_access(session, user, conversation)
    source_lang = payload.source_lang or conversation.source_lang
    target_lang = payload.target_lang or conversation.target_lang
    if target_lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=422, detail="Unsupported target language.")
    translated, provider = await _medical_translate(
        request,
        text=payload.text,
        source_lang=source_lang,
        target_lang=target_lang,
        mode=conversation.mode,
    )
    turn = TranslationTurn(
        tenant_id=user.tenant_id,
        conversation_id=conversation_id,
        speaker_role=payload.speaker_role,
        source_lang=source_lang,
        target_lang=target_lang,
        original_ciphertext=cipher.encrypt_text(payload.text),
        translated_ciphertext=cipher.encrypt_text(translated),
        provider=provider,
    )
    session.add(turn)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.translate.turn_created",
        resource=f"healthos/translate/{conversation_id}/turn/{turn.id}",
        details={"provider": provider},
    )
    return _turn_response(turn, cipher)


@router.get("/translate/conversations/{conversation_id}/transcript", response_model=list[TranslationTurnResponse])
async def translation_transcript(
    conversation_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[TranslationTurnResponse]:
    conversation = session.get(TranslationConversation, conversation_id)
    if conversation is None or conversation.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Translation conversation not found.")
    _ensure_conversation_access(session, user, conversation)
    turns = session.scalars(
        select(TranslationTurn)
        .where(TranslationTurn.conversation_id == conversation_id)
        .order_by(TranslationTurn.created_at.asc())
    ).all()
    return [_turn_response(turn, cipher) for turn in turns]


@router.post("/medications", response_model=MedicationResponse, status_code=status.HTTP_201_CREATED)
async def create_medication(
    payload: MedicationCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> MedicationResponse:
    _require_patient_write(session, user, payload.patient_id)
    existing = _active_medication_names(session, cipher, user.tenant_id, payload.patient_id)
    alerts = interaction_alerts(existing, payload.name)
    item = Medication(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        created_by=user.id,
        name_ciphertext=cipher.encrypt_text(payload.name),
        dosage_ciphertext=cipher.encrypt_text(payload.dosage),
        route=payload.route,
        schedule_ciphertext=cipher.encrypt_json(payload.schedule),
        active=True,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    session.add(item)
    session.flush()
    session.add(
        PatientHistoryItem(
            tenant_id=user.tenant_id,
            patient_id=payload.patient_id,
            kind=HistoryKind.MEDICATION.value,
            title=f"Started medication: {payload.name}",
            details_ciphertext=cipher.encrypt_json({"medication_id": item.id, "dosage": payload.dosage, "interactions": alerts}),
            occurred_at=item.created_at,
            created_by=user.id,
        )
    )
    _audit(
        request,
        user,
        event_type="healthos.medication.created",
        resource=f"healthos/medication/{item.id}",
        details={"patient_id": payload.patient_id, "interaction_count": len(alerts)},
    )
    return _medication_response(item, cipher, interactions=alerts)


@router.get("/patients/{patient_id}/medications", response_model=list[MedicationResponse])
async def list_medications(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
    active_only: bool = True,
) -> list[MedicationResponse]:
    _ensure_patient_access(session, user, patient_id)
    statement = select(Medication).where(
        Medication.tenant_id == user.tenant_id,
        Medication.patient_id == patient_id,
    )
    if active_only:
        statement = statement.where(Medication.active.is_(True))
    rows = session.scalars(statement.order_by(Medication.created_at.desc())).all()
    responses: list[MedicationResponse] = []
    for row in rows:
        names = _active_medication_names(session, cipher, user.tenant_id, patient_id, exclude_id=row.id)
        name = cipher.decrypt_text(row.name_ciphertext)
        responses.append(_medication_response(row, cipher, interactions=interaction_alerts(names, name)))
    return responses


@router.get("/patients/{patient_id}/medication-interactions")
async def medication_interactions(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> dict[str, Any]:
    _ensure_patient_access(session, user, patient_id)
    meds = _active_medication_names(session, cipher, user.tenant_id, patient_id)
    alerts: list[dict[str, str]] = []
    for index, medication in enumerate(meds):
        alerts.extend(interaction_alerts(meds[index + 1 :], medication))
    food = [alert for med in meds for alert in food_alert_for_medication(med)]
    return {"patient_id": patient_id, "drug_interactions": alerts, "food_alerts": food}


@router.post(
    "/medications/{medication_id}/dose-events",
    response_model=DoseEventResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_dose_event(
    medication_id: str,
    payload: DoseEventCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
) -> DoseEventResponse:
    medication = session.get(Medication, medication_id)
    if medication is None or medication.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Medication not found.")
    _require_patient_write(session, user, medication.patient_id)
    item = DoseEvent(
        tenant_id=user.tenant_id,
        patient_id=medication.patient_id,
        medication_id=medication_id,
        scheduled_at=payload.scheduled_at,
        taken_at=payload.taken_at,
        status=payload.status,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.medication.dose_event",
        resource=f"healthos/dose/{item.id}",
        details={"status": item.status},
    )
    return DoseEventResponse(
        id=item.id,
        medication_id=item.medication_id,
        patient_id=item.patient_id,
        scheduled_at=item.scheduled_at,
        taken_at=item.taken_at,
        status=item.status,
        created_at=item.created_at,
    )


@router.get("/patients/{patient_id}/missed-doses", response_model=list[DoseEventResponse])
async def missed_doses(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
) -> list[DoseEventResponse]:
    _ensure_patient_access(session, user, patient_id)
    rows = session.scalars(
        select(DoseEvent)
        .where(
            DoseEvent.tenant_id == user.tenant_id,
            DoseEvent.patient_id == patient_id,
            DoseEvent.status == "missed",
        )
        .order_by(DoseEvent.scheduled_at.desc())
    ).all()
    return [
        DoseEventResponse(
            id=row.id,
            medication_id=row.medication_id,
            patient_id=row.patient_id,
            scheduled_at=row.scheduled_at,
            taken_at=row.taken_at,
            status=row.status,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/reminders", response_model=ReminderResponse, status_code=status.HTTP_201_CREATED)
async def create_reminder(
    payload: ReminderCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> ReminderResponse:
    _require_patient_write(session, user, payload.patient_id)
    if payload.medication_id:
        medication = session.get(Medication, payload.medication_id)
        if medication is None or medication.patient_id != payload.patient_id:
            raise HTTPException(status_code=404, detail="Linked medication not found.")
    item = Reminder(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        medication_id=payload.medication_id,
        reminder_type=payload.reminder_type,
        scheduled_at=payload.scheduled_at,
        message_ciphertext=cipher.encrypt_text(payload.message),
        created_by=user.id,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.reminder.created",
        resource=f"healthos/reminder/{item.id}",
        details={"type": item.reminder_type},
    )
    return _reminder_response(item, cipher)


@router.get("/patients/{patient_id}/reminders", response_model=list[ReminderResponse])
async def list_reminders(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
    due_before: datetime | None = None,
) -> list[ReminderResponse]:
    _ensure_patient_access(session, user, patient_id)
    cutoff = due_before or datetime.now(UTC)
    rows = session.scalars(
        select(Reminder)
        .where(
            Reminder.tenant_id == user.tenant_id,
            Reminder.patient_id == patient_id,
            Reminder.status == "scheduled",
            Reminder.scheduled_at <= cutoff,
        )
        .order_by(Reminder.scheduled_at.asc())
    ).all()
    return [_reminder_response(item, cipher) for item in rows]


@router.post("/diet/plans", response_model=DietPlanResponse, status_code=status.HTTP_201_CREATED)
async def create_diet_plan(
    payload: DietPlanCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> DietPlanResponse:
    _require_patient_write(session, user, payload.patient_id)
    plan = personalized_diet(payload.condition, payload.patient_context)
    nutrition = nutrition_targets(payload.condition)
    item = DietPlan(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        created_by=user.id,
        condition=payload.condition,
        plan_ciphertext=cipher.encrypt_json(plan),
        nutrition_ciphertext=cipher.encrypt_json(nutrition),
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.diet.created",
        resource=f"healthos/diet/{item.id}",
        details={"condition": item.condition},
    )
    return _diet_response(item, cipher)


@router.get("/patients/{patient_id}/diet/plans", response_model=list[DietPlanResponse])
async def list_diet_plans(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[DietPlanResponse]:
    _ensure_patient_access(session, user, patient_id)
    rows = session.scalars(
        select(DietPlan)
        .where(DietPlan.tenant_id == user.tenant_id, DietPlan.patient_id == patient_id)
        .order_by(DietPlan.created_at.desc())
    ).all()
    return [_diet_response(item, cipher) for item in rows]


@router.post(
    "/telemedicine/sessions",
    response_model=TelemedicineResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_telemedicine_session(
    payload: TelemedicineCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> TelemedicineResponse:
    _require_patient_write(session, user, payload.patient_id)
    token = secrets.token_urlsafe(32)
    room_id = f"lyra-healthos-{secrets.token_urlsafe(12)}"
    item = TelemedicineSession(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        doctor_user_id=payload.doctor_user_id,
        created_by=user.id,
        scheduled_at=payload.scheduled_at,
        video_room_id=room_id,
        access_token_hash=hash_session_token(token, request.app.state.settings),
        report_ids_ciphertext=cipher.encrypt_json(payload.report_ids),
        notes_ciphertext=cipher.encrypt_text(""),
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.telemedicine.created",
        resource=f"healthos/telemedicine/{item.id}",
    )
    return _telemedicine_response(item, cipher, access_token=token)


@router.get("/patients/{patient_id}/telemedicine/sessions", response_model=list[TelemedicineResponse])
async def list_telemedicine_sessions(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[TelemedicineResponse]:
    _ensure_patient_access(session, user, patient_id)
    rows = session.scalars(
        select(TelemedicineSession)
        .where(
            TelemedicineSession.tenant_id == user.tenant_id,
            TelemedicineSession.patient_id == patient_id,
        )
        .order_by(TelemedicineSession.created_at.desc())
    ).all()
    return [_telemedicine_response(item, cipher) for item in rows]


@router.put("/telemedicine/sessions/{session_id}/notes", response_model=TelemedicineResponse)
async def update_telemedicine_notes(
    session_id: str,
    payload: TelemedicineNoteUpdate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> TelemedicineResponse:
    item = session.get(TelemedicineSession, session_id)
    if item is None or item.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Telemedicine session not found.")
    _require_patient_write(session, user, item.patient_id)
    item.notes_ciphertext = cipher.encrypt_text(payload.notes)
    if payload.status:
        item.status = payload.status
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.telemedicine.notes_updated",
        resource=f"healthos/telemedicine/{item.id}",
    )
    return _telemedicine_response(item, cipher)


@router.post("/caregivers", response_model=CaregiverResponse, status_code=status.HTTP_201_CREATED)
async def create_caregiver(
    payload: CaregiverCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> CaregiverResponse:
    _require_patient_write(session, user, payload.patient_id)
    item = CaregiverContact(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        name_ciphertext=cipher.encrypt_text(payload.name),
        relationship=payload.relationship,
        phone_ciphertext=cipher.encrypt_text(payload.phone) if payload.phone else None,
        email_ciphertext=cipher.encrypt_text(payload.email) if payload.email else None,
        notify_medication=payload.notify_medication,
        notify_appointments=payload.notify_appointments,
        created_by=user.id,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.caregiver.created",
        resource=f"healthos/caregiver/{item.id}",
    )
    return _caregiver_response(item, cipher)


@router.get("/patients/{patient_id}/caregivers", response_model=list[CaregiverResponse])
async def list_caregivers(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[CaregiverResponse]:
    _ensure_patient_access(session, user, patient_id)
    rows = session.scalars(
        select(CaregiverContact)
        .where(CaregiverContact.tenant_id == user.tenant_id, CaregiverContact.patient_id == patient_id)
        .order_by(CaregiverContact.created_at.desc())
    ).all()
    return [_caregiver_response(item, cipher) for item in rows]


@router.post("/caregiver-alerts", response_model=CaregiverAlertResponse, status_code=status.HTTP_201_CREATED)
async def create_caregiver_alert(
    payload: CaregiverAlertCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> CaregiverAlertResponse:
    _require_patient_write(session, user, payload.patient_id)
    item = CaregiverAlert(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        alert_type=payload.alert_type,
        severity=payload.severity,
        message_ciphertext=cipher.encrypt_text(payload.message),
        created_by=user.id,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.caregiver.alert_created",
        resource=f"healthos/caregiver-alert/{item.id}",
        details={"type": item.alert_type, "severity": item.severity},
    )
    return _alert_response(item, cipher)


@router.get("/patients/{patient_id}/caregiver-alerts", response_model=list[CaregiverAlertResponse])
async def list_caregiver_alerts(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> list[CaregiverAlertResponse]:
    _ensure_patient_access(session, user, patient_id)
    rows = session.scalars(
        select(CaregiverAlert)
        .where(CaregiverAlert.tenant_id == user.tenant_id, CaregiverAlert.patient_id == patient_id)
        .order_by(CaregiverAlert.created_at.desc())
    ).all()
    return [_alert_response(item, cipher) for item in rows]


@router.post("/consents", response_model=ConsentResponse, status_code=status.HTTP_201_CREATED)
async def create_consent(
    payload: ConsentCreate,
    request: Request,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
) -> ConsentResponse:
    _require_patient_write(session, user, payload.patient_id)
    if not payload.granted_to_user_id and not payload.granted_to_email:
        raise HTTPException(status_code=422, detail="Consent requires a user id or email.")
    item = ConsentRecord(
        tenant_id=user.tenant_id,
        patient_id=payload.patient_id,
        granted_to_user_id=payload.granted_to_user_id,
        granted_to_email=payload.granted_to_email.casefold() if payload.granted_to_email else None,
        scope=payload.scope,
        expires_at=payload.expires_at,
    )
    session.add(item)
    session.flush()
    _audit(
        request,
        user,
        event_type="healthos.consent.created",
        resource=f"healthos/consent/{item.id}",
        details={"scope": item.scope},
    )
    return _consent_response(item)


@router.get("/patients/{patient_id}/summary")
async def shared_patient_summary(
    patient_id: str,
    user: Annotated[HealthUser, Depends(current_user)],
    session: Annotated[Session, Depends(get_health_session)],
    cipher: Annotated[HealthDataCipher, Depends(get_cipher)],
) -> dict[str, Any]:
    patient = _ensure_patient_access(session, user, patient_id)
    medications = await list_medications(patient_id, user, session, cipher)
    reports = session.scalars(
        select(MedicalReport)
        .where(MedicalReport.tenant_id == user.tenant_id, MedicalReport.patient_id == patient_id)
        .order_by(MedicalReport.created_at.desc())
        .limit(5)
    ).all()
    alerts = session.scalars(
        select(CaregiverAlert)
        .where(CaregiverAlert.tenant_id == user.tenant_id, CaregiverAlert.patient_id == patient_id)
        .order_by(CaregiverAlert.created_at.desc())
        .limit(10)
    ).all()
    return {
        "patient": _patient_response(patient, cipher).model_dump(mode="json"),
        "active_medications": [item.model_dump(mode="json") for item in medications],
        "recent_report_summaries": [cipher.decrypt_text(item.doctor_summary_ciphertext) for item in reports],
        "open_alerts": [_alert_response(item, cipher).model_dump(mode="json") for item in alerts if item.status == "open"],
    }
