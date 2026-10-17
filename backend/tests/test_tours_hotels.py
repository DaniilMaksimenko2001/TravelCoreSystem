from collections.abc import Generator
from types import SimpleNamespace

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.tours import router as tours_router
from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.db.tables import Base
from app.models.country_model import Country
from app.models.user_model import UserRole


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def create_test_session() -> tuple[Session, Engine]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine)()
    return testing_session, engine


def create_test_app(session: Session) -> FastAPI:
    app = FastAPI()
    app.include_router(tours_router)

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
    return app


def headers(role: str = "admin") -> dict[str, str]:
    return {"Authorization": f"Bearer {role}-token"}


def add_country(session: Session) -> int:
    country = Country(name="Canada", code="CA")
    session.add(country)
    session.commit()
    return country.id


def test_tour_crud_filtering_and_decimal_response() -> None:
    session, engine = create_test_session()
    try:
        country_id = add_country(session)
        with TestClient(create_test_app(session)) as client:
            response = client.post(
                "/tours",
                headers=headers(),
                json={
                    "name": "Canadian Rockies",
                    "description": "Mountain tour",
                    "country_id": country_id,
                    "duration_days": 7,
                    "base_price": "1299.90",
                },
            )
            assert response.status_code == 201
            tour = response.json()
            assert tour["base_price"] == 1299.9
            assert isinstance(tour["base_price"], (int, float))

            filtered = client.get(
                f"/tours?country_id={country_id}&min_price=1000&max_price=1500",
                headers=headers("manager"),
            )
            assert filtered.status_code == 200
            assert [item["id"] for item in filtered.json()] == [tour["id"]]
            assert client.get(f"/tours/{tour['id']}", headers=headers()).status_code == 200

            updated = client.put(
                f"/tours/{tour['id']}",
                headers=headers(),
                json={"duration_days": 8, "is_active": False, "description": None},
            )
            assert updated.status_code == 200
            assert updated.json()["duration_days"] == 8
            assert updated.json()["description"] is None
            assert client.get(
                f"/tours?is_active=true", headers=headers()
            ).json() == []

            assert client.delete(
                f"/tours/{tour['id']}", headers=headers()
            ).status_code == 204
            assert client.get(f"/tours/{tour['id']}", headers=headers()).status_code == 404
    finally:
        session.close()
        engine.dispose()


def test_tour_rejects_missing_country() -> None:
    session, engine = create_test_session()
    try:
        with TestClient(create_test_app(session)) as client:
            tour_response = client.post(
                "/tours",
                headers=headers(),
                json={
                    "name": "Unknown Country Tour",
                    "country_id": 999,
                    "duration_days": 3,
                    "base_price": "500.00",
                },
            )
            assert tour_response.status_code == 404
    finally:
        session.close()
        engine.dispose()


def test_catalog_reads_require_auth_and_writes_require_admin() -> None:
    session, engine = create_test_session()
    try:
        country_id = add_country(session)
        with TestClient(create_test_app(session)) as client:
            assert client.get("/tours").status_code == 401
            assert client.get("/tours", headers=headers("manager")).status_code == 200
            assert client.post(
                "/tours",
                headers=headers("manager"),
                json={
                    "name": "Manager Tour",
                    "country_id": country_id,
                    "duration_days": 2,
                    "base_price": "100.00",
                },
            ).status_code == 403
    finally:
        session.close()
        engine.dispose()
