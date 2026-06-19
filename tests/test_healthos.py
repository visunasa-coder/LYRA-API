from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lyra_api.config import Settings
from lyra_api.healthos.clinical import build_soap_note
from lyra_api.main import create_app


def test_build_soap_note_extracts_labelled_sections() -> None:
    soap = build_soap_note(
        "Subjective: Patient reports cough and fatigue. "
        "Objective: BP 128/82 and temperature 99 F. "
        "Assessment: likely viral URI. "
        "Plan: continue fluids and follow up in 3 days."
    )

    assert soap["subjective"] == ["Patient reports cough and fatigue"]
    assert soap["objective"] == ["BP 128/82 and temperature 99 F"]
    assert soap["assessment"] == ["likely viral URI"]
    assert soap["plan"] == ["continue fluids and follow up in 3 days"]


def _register_response(
    client: TestClient,
    *,
    role: str = "patient",
    email: str | None = None,
    headers: dict[str, str] | None = None,
):
    response = client.post(
        "/v1/healthos/auth/register",
        headers=headers or {},
        json={
            "tenant_name": "HealthOS Test",
            "email": email or f"{role}@example.test",
            "password": "correct-horse-battery",
            "full_name": f"Test {role.title()}",
            "role": role,
        },
    )
    assert response.status_code == 201, response.text
    return response


def _register(
    client: TestClient,
    *,
    role: str = "patient",
    email: str | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, str]:
    response = _register_response(
        client,
        role=role,
        email=email,
        headers=headers,
    )
    payload = response.json()
    return {"Authorization": f"Bearer {payload['access_token']}"}


def _bootstrap_headers() -> dict[str, str]:
    return {"X-LYRA-Bootstrap-Token": "test-bootstrap-token"}


def _patient(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post(
        "/v1/healthos/patients",
        headers=headers,
        json={
            "external_id": "MRN-001",
            "demographics": {
                "name": "Anita Kumar",
                "age": 52,
                "sex": "female",
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def limited_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        environment="test",
        database_path=tmp_path / "lyra-test.db",
        gemini_secret_path=tmp_path / "gemini-key.dpapi",
        bootstrap_admin_token="test-bootstrap-token",
        key_hash_secret="test-key-hash-secret",
        rate_limit_per_minute=1,
        rate_limit_per_session_per_minute=1_000,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_healthos_report_history_scribe_and_translation(client: TestClient) -> None:
    headers = _register(client)
    patient_id = _patient(client, headers)

    history = client.post(
        f"/v1/healthos/patients/{patient_id}/history",
        headers=headers,
        json={
            "kind": "diagnosis",
            "title": "Type 2 diabetes",
            "details": {"status": "active"},
        },
    )
    assert history.status_code == 201, history.text

    report = client.post(
        "/v1/healthos/reports/interpret",
        headers=headers,
        data={
            "patient_id": patient_id,
            "report_text": "Hemoglobin: 10.2 g/dL\nFasting glucose: 132 mg/dL",
        },
    )
    assert report.status_code == 201, report.text
    report_payload = report.json()
    assert report_payload["values"][0]["name"] == "hemoglobin"
    assert any(item["status"] == "high" for item in report_payload["values"])
    assert "not a diagnosis" in report_payload["patient_explanation"].lower()

    scribe = client.post(
        "/v1/healthos/scribe/notes",
        headers=headers,
        data={
            "patient_id": patient_id,
            "transcript_text": (
                "Patient reports fever and cough. BP 128/82. "
                "Assessment likely viral URI. Plan: continue fluids and follow up."
            ),
        },
    )
    assert scribe.status_code == 201, scribe.text
    scribe_payload = scribe.json()
    note_id = scribe_payload["id"]
    assert scribe_payload["soap"]["subjective"]
    assert scribe_payload["soap"]["plan"] == ["continue fluids and follow up"]
    assert client.get(
        f"/v1/healthos/scribe/notes/{note_id}/export.json",
        headers=headers,
    ).status_code == 200
    assert client.get(
        f"/v1/healthos/scribe/notes/{note_id}/export.pdf",
        headers=headers,
    ).headers["content-type"] == "application/pdf"

    conversation = client.post(
        "/v1/healthos/translate/conversations",
        headers=headers,
        json={
            "patient_id": patient_id,
            "mode": "patient",
            "source_lang": "English",
            "target_lang": "Tamil",
        },
    )
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]
    turn = client.post(
        f"/v1/healthos/translate/conversations/{conversation_id}/turns",
        headers=headers,
        json={"text": "Take this medicine after food.", "speaker_role": "doctor"},
    )
    assert turn.status_code == 201, turn.text
    transcript = client.get(
        f"/v1/healthos/translate/conversations/{conversation_id}/transcript",
        headers=headers,
    )
    assert transcript.status_code == 200
    assert transcript.json()[0]["original"] == "Take this medicine after food."

    timeline = client.get(
        f"/v1/healthos/patients/{patient_id}/timeline",
        headers=headers,
    )
    assert timeline.status_code == 200
    timeline_events = timeline.json()
    event_types = [event["event_type"] for event in timeline_events]
    assert set(event_types) >= {
        "patient_created",
        "diagnosis",
        "report",
        "scribe_note",
    }
    assert event_types.count("report") == 1
    assert event_types.count("scribe_note") == 1


def test_healthos_phase_two_and_three_modules(client: TestClient) -> None:
    headers = _register(client)
    patient_id = _patient(client, headers)

    warfarin = client.post(
        "/v1/healthos/medications",
        headers=headers,
        json={
            "patient_id": patient_id,
            "name": "Warfarin",
            "dosage": "5 mg",
            "schedule": {"times": ["20:00"]},
        },
    )
    assert warfarin.status_code == 201, warfarin.text
    aspirin = client.post(
        "/v1/healthos/medications",
        headers=headers,
        json={
            "patient_id": patient_id,
            "name": "Aspirin",
            "dosage": "75 mg",
            "schedule": {"times": ["08:00"]},
        },
    )
    assert aspirin.status_code == 201, aspirin.text
    assert aspirin.json()["interactions"]

    dose = client.post(
        f"/v1/healthos/medications/{warfarin.json()['id']}/dose-events",
        headers=headers,
        json={"scheduled_at": "2026-06-19T08:00:00+00:00", "status": "missed"},
    )
    assert dose.status_code == 201, dose.text
    missed = client.get(
        f"/v1/healthos/patients/{patient_id}/missed-doses",
        headers=headers,
    )
    assert missed.status_code == 200
    assert missed.json()[0]["status"] == "missed"

    reminder = client.post(
        "/v1/healthos/reminders",
        headers=headers,
        json={
            "patient_id": patient_id,
            "medication_id": warfarin.json()["id"],
            "reminder_type": "medication",
            "scheduled_at": "2026-06-19T08:00:00+00:00",
            "message": "Take warfarin after breakfast.",
        },
    )
    assert reminder.status_code == 201, reminder.text

    diet = client.post(
        "/v1/healthos/diet/plans",
        headers=headers,
        json={"patient_id": patient_id, "condition": "diabetes"},
    )
    assert diet.status_code == 201, diet.text
    assert diet.json()["nutrition"]["targets"]["carbs_per_meal_g"] == 45

    session = client.post(
        "/v1/healthos/telemedicine/sessions",
        headers=headers,
        json={"patient_id": patient_id, "report_ids": []},
    )
    assert session.status_code == 201, session.text
    assert session.json()["access_token"]
    assert session.json()["video_room_id"].startswith("lyra-healthos-")

    caregiver = client.post(
        "/v1/healthos/caregivers",
        headers=headers,
        json={
            "patient_id": patient_id,
            "name": "Ravi Kumar",
            "relationship": "son",
            "phone": "+910000000000",
        },
    )
    assert caregiver.status_code == 201, caregiver.text
    alert = client.post(
        "/v1/healthos/caregiver-alerts",
        headers=headers,
        json={
            "patient_id": patient_id,
            "alert_type": "missed_medication",
            "severity": "warning",
            "message": "Warfarin dose was missed.",
        },
    )
    assert alert.status_code == 201, alert.text
    summary = client.get(
        f"/v1/healthos/patients/{patient_id}/summary",
        headers=headers,
    )
    assert summary.status_code == 200
    assert summary.json()["open_alerts"]

    timeline = client.get(
        f"/v1/healthos/patients/{patient_id}/timeline",
        headers=headers,
    )
    assert timeline.status_code == 200
    event_types = {event["event_type"] for event in timeline.json()}
    assert event_types >= {
        "patient_created",
        "medication",
        "medication_reminder",
        "diet_plan",
        "telemedicine_session",
        "caregiver",
    }


def test_healthos_patient_role_cannot_read_other_patients(client: TestClient) -> None:
    doctor_headers = _register(client, role="doctor")
    patient_id = _patient(client, doctor_headers)
    patient_headers = _register(client, role="patient")

    response = client.get(
        f"/v1/healthos/patients/{patient_id}",
        headers=patient_headers,
    )
    assert response.status_code == 403


def test_public_registration_cannot_self_assign_privileged_roles(
    client: TestClient,
) -> None:
    doctor = _register_response(
        client,
        role="doctor",
        email="self-doctor@example.test",
    ).json()
    assert doctor["user"]["role"] == "patient"

    admin = _register_response(
        client,
        role="admin",
        email="self-admin@example.test",
    ).json()
    assert admin["user"]["role"] == "patient"

    bootstrap_doctor = _register_response(
        client,
        role="doctor",
        email="approved-doctor@example.test",
        headers=_bootstrap_headers(),
    ).json()
    assert bootstrap_doctor["user"]["role"] == "doctor"

    bootstrap_admin = _register_response(
        client,
        role="admin",
        email="approved-admin@example.test",
        headers=_bootstrap_headers(),
    ).json()
    assert bootstrap_admin["user"]["role"] == "admin"

    admin_headers = {"Authorization": f"Bearer {bootstrap_admin['access_token']}"}
    approved_by_admin = _register_response(
        client,
        role="doctor",
        email="admin-approved-doctor@example.test",
        headers=admin_headers,
    ).json()
    assert approved_by_admin["user"]["role"] == "doctor"


def test_caregiver_patient_listing_requires_explicit_consent(
    client: TestClient,
) -> None:
    doctor_headers = _register(
        client,
        role="doctor",
        email="consent-doctor@example.test",
        headers=_bootstrap_headers(),
    )
    patient_id = _patient(client, doctor_headers)
    caregiver = _register_response(
        client,
        role="caregiver",
        email="caregiver@example.test",
        headers=_bootstrap_headers(),
    ).json()
    caregiver_headers = {"Authorization": f"Bearer {caregiver['access_token']}"}

    assert client.get(
        f"/v1/healthos/patients/{patient_id}",
        headers=caregiver_headers,
    ).status_code == 403
    list_without_consent = client.get(
        "/v1/healthos/patients",
        headers=caregiver_headers,
    )
    assert list_without_consent.status_code == 200
    assert list_without_consent.json() == []

    consent = client.post(
        "/v1/healthos/consents",
        headers=doctor_headers,
        json={
            "patient_id": patient_id,
            "granted_to_user_id": caregiver["user"]["id"],
            "scope": "summary:read",
        },
    )
    assert consent.status_code == 201, consent.text

    assert client.get(
        f"/v1/healthos/patients/{patient_id}",
        headers=caregiver_headers,
    ).status_code == 200
    list_with_consent = client.get(
        "/v1/healthos/patients",
        headers=caregiver_headers,
    )
    assert list_with_consent.status_code == 200
    assert [item["id"] for item in list_with_consent.json()] == [patient_id]


def test_unlinked_report_scribe_and_translation_are_creator_or_admin_only(
    client: TestClient,
) -> None:
    owner_headers = _register(
        client,
        role="doctor",
        email="owner-doctor@example.test",
        headers=_bootstrap_headers(),
    )
    other_headers = _register(
        client,
        role="doctor",
        email="other-doctor@example.test",
        headers=_bootstrap_headers(),
    )
    admin_headers = _register(
        client,
        role="admin",
        email="phi-admin@example.test",
        headers=_bootstrap_headers(),
    )

    report = client.post(
        "/v1/healthos/reports/interpret",
        headers=owner_headers,
        data={"report_text": "Hemoglobin: 10.2 g/dL"},
    )
    assert report.status_code == 201, report.text
    report_id = report.json()["id"]
    assert client.get(
        f"/v1/healthos/reports/{report_id}",
        headers=other_headers,
    ).status_code == 403
    assert client.get(
        f"/v1/healthos/reports/{report_id}",
        headers=owner_headers,
    ).status_code == 200
    assert client.get(
        f"/v1/healthos/reports/{report_id}",
        headers=admin_headers,
    ).status_code == 200

    note = client.post(
        "/v1/healthos/scribe/notes",
        headers=owner_headers,
        data={"transcript_text": "Patient reports cough. Plan: follow up."},
    )
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    assert client.get(
        f"/v1/healthos/scribe/notes/{note_id}",
        headers=other_headers,
    ).status_code == 403
    assert client.get(
        f"/v1/healthos/scribe/notes/{note_id}/export.json",
        headers=other_headers,
    ).status_code == 403

    conversation = client.post(
        "/v1/healthos/translate/conversations",
        headers=owner_headers,
        json={
            "mode": "patient",
            "source_lang": "English",
            "target_lang": "Tamil",
        },
    )
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]
    turn = client.post(
        f"/v1/healthos/translate/conversations/{conversation_id}/turns",
        headers=owner_headers,
        json={"text": "Take medicine after food."},
    )
    assert turn.status_code == 201, turn.text
    assert client.get(
        f"/v1/healthos/translate/conversations/{conversation_id}/transcript",
        headers=other_headers,
    ).status_code == 403
    assert client.get(
        f"/v1/healthos/translate/conversations/{conversation_id}/transcript",
        headers=owner_headers,
    ).status_code == 200


def test_healthos_login_is_rate_limited(limited_client: TestClient) -> None:
    _register_response(
        limited_client,
        role="patient",
        email="limited-login@example.test",
    )
    first = limited_client.post(
        "/v1/healthos/auth/login",
        json={
            "email": "limited-login@example.test",
            "password": "wrong-password",
        },
    )
    assert first.status_code == 401
    second = limited_client.post(
        "/v1/healthos/auth/login",
        json={
            "email": "limited-login@example.test",
            "password": "still-wrong",
        },
    )
    assert second.status_code == 429
