from collections.abc import Generator
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.client import client_router
from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.db.tables import Base
from app.models.user_model import UserRole


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


@pytest.fixture
def session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine)()
    try:
        yield testing_session
    finally:
        testing_session.close()
        engine.dispose()


@pytest.fixture
def client(session: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(client_router)

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    def override_current_user(
        token: str = Depends(oauth2_scheme),
    ) -> SimpleNamespace:
        if token not in {"admin-token", "manager-token", "viewer-token"}:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )
        role = (
            UserRole.ADMIN
            if token == "admin-token"
            else UserRole.MANAGER
            if token == "manager-token"
            else SimpleNamespace(value="viewer")
        )
        return SimpleNamespace(role=role)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user
    with TestClient(app) as test_client:
        yield test_client


def headers(role: str = "manager") -> dict[str, str]:
    return {"Authorization": f"Bearer {role}-token"}


def payload(passport: str = "P-100") -> dict[str, str]:
    return {
        "name": "Alex",
        "surname": "Ivanov",
        "email": "alex@example.com",
        "phone": "+70000000000",
        "passport": passport,
    }


def test_client_create_list_update_and_delete(client: TestClient) -> None:
    created_response = client.post("/clients", json=payload(), headers=headers())
    assert created_response.status_code == 201
    created = created_response.json()
    assert created["created_at"]
    assert created["email"] == "alex@example.com"

    listed = client.get("/clients", headers=headers())
    assert listed.status_code == 200
    assert listed.json() == [created]

    updated_payload = payload(passport="P-200")
    updated_payload["name"] = "Alexandra"
    updated_response = client.put(
        f"/clients/{created['id']}", json=updated_payload, headers=headers()
    )
    assert updated_response.status_code == 200
    assert updated_response.json()["name"] == "Alexandra"
    assert updated_response.json()["passport"] == "P-200"

    deleted = client.delete(f"/clients/{created['id']}", headers=headers())
    assert deleted.status_code == 204
    assert client.get("/clients", headers=headers()).json() == []


def test_client_update_and_delete_return_not_found(client: TestClient) -> None:
    assert client.put(
        "/clients/999", json=payload(), headers=headers()
    ).status_code == 404
    assert client.delete("/clients/999", headers=headers()).status_code == 404


def test_client_duplicate_passport_returns_conflict(client: TestClient) -> None:
    assert client.post("/clients", json=payload(), headers=headers()).status_code == 201
    duplicate = client.post("/clients", json=payload(), headers=headers())
    assert duplicate.status_code == 409


def test_client_endpoints_require_authenticated_role(client: TestClient) -> None:
    assert client.get("/clients").status_code == 401
    assert client.post(
        "/clients", json=payload(), headers={"Authorization": "Bearer invalid"}
    ).status_code == 401
    assert client.get("/clients", headers=headers("viewer")).status_code == 403
