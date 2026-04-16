"""Integration-level tests for the webhook endpoint."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from gitlab_reviewer.main import app  # noqa: E402

client = TestClient(app)


MR_OPEN_PAYLOAD = {
    "object_kind": "merge_request",
    "event_type": "merge_request",
    "user": {"id": 1, "name": "Alice", "username": "alice"},
    "project": {
        "id": 42,
        "name": "my-repo",
        "path_with_namespace": "org/my-repo",
        "web_url": "https://gitlab.example.com/org/my-repo",
    },
    "object_attributes": {
        "id": 100,
        "iid": 7,
        "title": "Add greeting feature",
        "state": "opened",
        "action": "open",
        "source_branch": "feature/greeting",
        "target_branch": "main",
        "last_commit": {"id": "abc123def456"},
        "work_in_progress": False,
        "draft": False,
    },
}


def test_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_webhook_non_mr_event():
    resp = client.post(
        "/webhook/gitlab",
        json={"object_kind": "push"},
        headers={"X-Gitlab-Event": "Push Hook"},
    )
    assert resp.status_code == 200
    assert resp.json()["accepted"] is False


def test_webhook_mr_open_accepted():
    # Mock handle_mr_event so the background task doesn't call real GitLab API
    with patch(
        "gitlab_reviewer.main.handle_mr_event", new_callable=AsyncMock
    ) as mock_handler:
        resp = client.post(
            "/webhook/gitlab",
            json=MR_OPEN_PAYLOAD,
            headers={"X-Gitlab-Event": "Merge Request Hook"},
        )
    assert resp.status_code == 202
    data = resp.json()
    assert data["accepted"] is True
    assert data["mr_iid"] == 7
    mock_handler.assert_called_once()


def test_webhook_invalid_payload():
    resp = client.post(
        "/webhook/gitlab",
        json={"garbage": True},
        headers={"X-Gitlab-Event": "Merge Request Hook"},
    )
    assert resp.status_code in (422, 400)  # FastAPI version may differ


def test_webhook_secret_validation(monkeypatch):
    monkeypatch.setattr("gitlab_reviewer.main.settings.webhook_secret", "my-secret")

    # Missing token
    resp = client.post(
        "/webhook/gitlab",
        json=MR_OPEN_PAYLOAD,
        headers={"X-Gitlab-Event": "Merge Request Hook"},
    )
    assert resp.status_code == 401

    # Wrong token
    resp = client.post(
        "/webhook/gitlab",
        json=MR_OPEN_PAYLOAD,
        headers={
            "X-Gitlab-Event": "Merge Request Hook",
            "X-Gitlab-Token": "wrong",
        },
    )
    assert resp.status_code == 403

    # Correct token — mock the handler so no real calls are made
    with patch("gitlab_reviewer.main.handle_mr_event", new_callable=AsyncMock):
        resp = client.post(
            "/webhook/gitlab",
            json=MR_OPEN_PAYLOAD,
            headers={
                "X-Gitlab-Event": "Merge Request Hook",
                "X-Gitlab-Token": "my-secret",
            },
        )
    assert resp.status_code == 202
