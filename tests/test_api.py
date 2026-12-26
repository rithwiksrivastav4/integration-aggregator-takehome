import time
import pytest

from fastapi.testclient import TestClient
from app.main import app
from app.bao import BaoClient


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("BAO_ADDR", "http://localhost:8200")
    monkeypatch.setenv("BAO_TOKEN", "fake-test-token")
    monkeypatch.setenv("OPERATOR_API_KEY", "test-operator")
    monkeypatch.setenv("CALLER_API_KEY", "test-caller")
    monkeypatch.setenv(
        "REDIRECT_URL",
        "http://localhost:8000/callback",
    )

    async def mock_bao(self, method, path, payload=None):
        if path == "oauth2/auth-code-url":
            return {"url": "https://example.com/authorize"}

        if method == "GET" and path.startswith("oauth2/creds/"):
            return {
                "access_token": "fake-oauth-token",
                "type": "Bearer"
            }

        return {}

    monkeypatch.setattr(BaoClient, "call", mock_bao)

    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_unauthorized(client):
    response = client.get("/github/test-user")
    assert response.status_code == 401


def test_invalid_state(client):
    response = client.get(
        "/callback",
        params={"code": "test-code", "state": "invalid"}
    )

    assert response.status_code == 400


def test_full_oauth_flow(client):
    operator = {"x-api-key": "test-operator"}
    caller = {"x-api-key": "test-caller"}

    response = client.post(
        "/providers",
        headers=operator,
        json={
            "name": "github",
            "provider": "github",
            "client_id": "test-client",
            "client_secret": "fake-client-secret",
            "scopes": ["read:user"]
        }
    )

    assert response.status_code == 201
    assert "fake-client-secret" not in response.text

    response = client.post(
        "/providers/github/users/test-user/connect",
        headers=caller
    )

    assert response.status_code == 200
    state = response.json()["state"]

    response = client.get(
        "/callback",
        params={"code": "test-code", "state": state}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "connected"

    replay = client.get(
        "/callback",
        params={"code": "test-code", "state": state}
    )

    assert replay.status_code == 400

    response = client.get(
        "/github/test-user",
        headers=caller
    )

    assert response.status_code == 202
    request_id = response.json()["request_id"]
    assert response.headers["location"] == f"/requests/{request_id}"

    for _ in range(50):
        result = client.get(
            f"/requests/{request_id}",
            headers=caller
        )

        if result.status_code == 200:
            assert result.json()["status"] == "completed"
            assert result.json()["access_token"] == "fake-oauth-token"
            return

        assert result.status_code == 202
        time.sleep(0.1)

    pytest.fail("Token retrieval timed out")
