from datetime import datetime
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import auth
from app.models.user_model import UserRole


def test_login_returns_access_token_and_user(monkeypatch) -> None:
    user = SimpleNamespace(
        id=12,
        username="alex",
        name="Alex",
        surname="Ivanov",
        patronym=None,
        email="alex@example.com",
        role=UserRole.MANAGER,
        is_active=True,
        created_at=datetime(2026, 1, 1),
    )

    async def fake_login(username: str, password: str):
        assert username == "alex"
        assert password == "valid-password"
        return "signed-test-token", user

    monkeypatch.setattr(auth, "login", fake_login)
    app = FastAPI()
    app.include_router(auth.router)

    response = TestClient(app).post(
        "/auth/login", json={"username": "alex", "password": "valid-password"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"] == "signed-test-token"
    assert body["token_type"] == "bearer"
    assert body["user"]["id"] == 12
    assert body["user"]["username"] == "alex"
    assert body["user"]["role"] == "manager"
