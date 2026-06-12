from fastapi.testclient import TestClient

from conftest import auth, issue_key


def test_automation_requires_independent_approval(client: TestClient) -> None:
    requester_key = issue_key(
        client, tenant_name="Operations", key_name="requester"
    )
    approver_key = issue_key(
        client, tenant_name="Operations", key_name="approver"
    )
    created = client.post(
        "/v1/automations",
        headers=auth(requester_key),
        json={
            "domain": "traffic",
            "action": "Prepare a congestion analysis report",
            "payload": {"zone": "north"},
            "justification": "Morning operator review",
        },
    )
    assert created.status_code == 201, created.text
    automation_id = created.json()["id"]
    assert created.json()["status"] == "pending_approval"

    self_approval = client.post(
        f"/v1/automations/{automation_id}/approve",
        headers=auth(requester_key),
    )
    assert self_approval.status_code == 409

    approved = client.post(
        f"/v1/automations/{automation_id}/approve",
        headers=auth(approver_key),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    audit = client.get("/v1/audit/events", headers=auth(approver_key))
    assert audit.status_code == 200
    event_types = {event["event_type"] for event in audit.json()}
    assert "automation.requested" in event_types
    assert "automation.approved" in event_types

