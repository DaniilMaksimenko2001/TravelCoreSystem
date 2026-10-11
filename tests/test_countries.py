from collections.abc import Generator
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.countries import router
from app.core.dependencies import require_role
from app.core.security import get_current_user
from app.db.tables import Base
from app.core.dependencies import get_db
from app.models.country_model import Country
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
    app.include_router(router)

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    def override_current_user(
        token: str = Depends(oauth2_scheme),
    ) -> SimpleNamespace:
        if token not in {"admin-token", "manager-token"}:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )
        role = UserRole.ADMIN if token == "admin-token" else UserRole.MANAGER
        return SimpleNamespace(role=role)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user
    with TestClient(app) as test_client:
        yield test_client


def admin_headers() -> dict[str, str]:
    return {"Authorization": "Bearer admin-token"}


def test_create_get_update_delete_country(client: TestClient) -> None:
    created = client.post(
        "/countries", json={"name": "Canada", "code": "ca"}, headers=admin_headers()
    )
    assert created.status_code == 201
    country = created.json()
    assert country["code"] == "CA"

    fetched = client.get(f"/countries/{country['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == country

    updated = client.put(
        f"/countries/{country['id']}",
        json={"name": "Canadian Federation"},
        headers=admin_headers(),
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Canadian Federation"

    deleted = client.delete(
        f"/countries/{country['id']}", headers=admin_headers()
    )
    assert deleted.status_code == 204
    assert client.get(f"/countries/{country['id']}").status_code == 404


@pytest.mark.parametrize(
    ("payload", "existing"),
    [
        ({"name": "Canada", "code": "MX"}, {"name": "Canada", "code": "CA"}),
        ({"name": "Mexico", "code": "CA"}, {"name": "Canada", "code": "CA"}),
    ],
)
def test_duplicate_name_or_code_returns_conflict(
    client: TestClient, payload: dict[str, str], existing: dict[str, str]
) -> None:
    assert client.post(
        "/countries", json=existing, headers=admin_headers()
    ).status_code == 201
    response = client.post("/countries", json=payload, headers=admin_headers())
    assert response.status_code == 409


def test_missing_country_returns_not_found(client: TestClient) -> None:
    assert client.get("/countries/999").status_code == 404
    assert client.put(
        "/countries/999",
        json={"name": "Nowhere"},
        headers=admin_headers(),
    ).status_code == 404
    assert client.delete("/countries/999", headers=admin_headers()).status_code == 404


def test_country_mutations_require_admin(client: TestClient) -> None:
    assert client.post("/countries", json={"name": "Canada", "code": "CA"}).status_code == 401

    response = client.post(
        "/countries",
        json={"name": "Canada", "code": "CA"},
        headers={"Authorization": "Bearer manager-token"},
    )
    assert response.status_code == 403


def test_country_pagination_and_search(
    client: TestClient, session: Session
) -> None:
    session.add_all(
        [
            Country(name="Canada", code="CA"),
            Country(name="Cameroon", code="CM"),
            Country(name="Japan", code="JP"),
        ]
    )
    session.commit()

    page = client.get("/countries?page=1&size=1")
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert len(page.json()["items"]) == 1

    search = client.get("/countries?search=Ca")
    assert search.status_code == 200
    assert search.json()["total"] == 2
    assert {item["name"] for item in search.json()["items"]} == {
        "Canada",
        "Cameroon",
    }


def test_invalid_country_code_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/countries",
        json={"name": "Invalid", "code": "A1"},
        headers=admin_headers(),
    )
    assert response.status_code == 422
