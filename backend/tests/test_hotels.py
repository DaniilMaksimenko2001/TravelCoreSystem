from collections.abc import Generator
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.hotels import router as hotels_router
from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.db.tables import Base
from app.models.country_model import Country
from app.models.hotel_model import Hotel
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
    testing_session.add_all(
        [
            Country(name="Canada", code="CA"),
            Country(name="Japan", code="JP"),
        ]
    )
    testing_session.commit()
    try:
        yield testing_session
    finally:
        testing_session.close()
        engine.dispose()


@pytest.fixture
def client(session: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(hotels_router)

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


def headers(role: str = "manager") -> dict[str, str]:
    return {"Authorization": f"Bearer {role}-token"}


def hotel_payload(
    session: Session,
    *,
    name: str = "North Star",
    city: str = "Toronto",
    country_code: str = "CA",
) -> dict:
    country_id = session.query(Country).filter_by(code=country_code).one().id
    return {
        "country_id": country_id,
        "city": city,
        "name": name,
        "stars": 4,
        "price_per_night": "180.50",
    }


def test_hotel_crud_pagination_filters_and_soft_deactivation(
    client: TestClient, session: Session
) -> None:
    created = client.post("/hotels", headers=headers(), json=hotel_payload(session))
    assert created.status_code == 201
    hotel = created.json()
    assert hotel["stars"] == 4
    assert hotel["price_per_night"] == "180.50"
    assert hotel["is_active"] is True
    assert "address" not in hotel

    second_payload = hotel_payload(
        session, name="Harbour Hotel", city="Vancouver", country_code="CA"
    )
    assert client.post(
        "/hotels", headers=headers("admin"), json=second_payload
    ).status_code == 201

    filtered = client.get(
        f"/hotels?country_id={hotel['country_id']}&city=toronto&is_active=true&page=1&size=1",
        headers=headers("admin"),
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert [item["id"] for item in filtered.json()["items"]] == [hotel["id"]]
    assert client.get(f"/hotels/{hotel['id']}", headers=headers()).status_code == 200

    updated = client.put(
        f"/hotels/{hotel['id']}",
        headers=headers("admin"),
        json={"price_per_night": "200.00", "stars": 5},
    )
    assert updated.status_code == 200
    assert updated.json()["price_per_night"] == "200.00"
    assert updated.json()["stars"] == 5

    deleted = client.delete(f"/hotels/{hotel['id']}", headers=headers())
    assert deleted.status_code == 204
    assert client.get(f"/hotels/{hotel['id']}", headers=headers()).status_code == 200
    assert client.get(
        f"/hotels?country_id={hotel['country_id']}&is_active=false",
        headers=headers(),
    ).json()["items"][0]["is_active"] is False
    assert session.get(Hotel, hotel["id"]).is_active is False


def test_hotels_validate_duplicates_countries_stars_prices_and_auth(
    client: TestClient, session: Session
) -> None:
    payload = hotel_payload(session)
    assert client.post("/hotels", headers=headers(), json=payload).status_code == 201
    assert client.post("/hotels", headers=headers(), json=payload).status_code == 409

    invalid_country = {**payload, "name": "Unknown Country", "country_id": 999}
    assert client.post(
        "/hotels", headers=headers(), json=invalid_country
    ).status_code == 404
    assert client.post(
        "/hotels", headers=headers(), json={**payload, "name": "Bad Stars", "stars": 6}
    ).status_code == 422
    assert client.post(
        "/hotels",
        headers=headers(),
        json={**payload, "name": "Free Hotel", "price_per_night": "0.00"},
    ).status_code == 422
    assert client.post(
        "/hotels",
        headers={"Authorization": "Bearer invalid"},
        json=payload,
    ).status_code == 401

    assert client.get("/hotels").status_code == 401
    assert client.put(
        "/hotels/1", headers=headers("viewer"), json={"stars": 3}
    ).status_code == 401


def test_hotels_filter_by_country(client: TestClient, session: Session) -> None:
    canada_payload = hotel_payload(session, name="Maple Inn", country_code="CA")
    japan_payload = hotel_payload(session, name="Sakura Hotel", country_code="JP")
    client.post("/hotels", headers=headers(), json=canada_payload)
    client.post("/hotels", headers=headers(), json=japan_payload)

    response = client.get(
        f"/hotels?country_id={canada_payload['country_id']}", headers=headers()
    )

    assert response.status_code == 200
    assert [hotel["name"] for hotel in response.json()["items"]] == ["Maple Inn"]


def test_hotels_search_name_case_insensitively(
    client: TestClient, session: Session
) -> None:
    client.post(
        "/hotels",
        headers=headers(),
        json=hotel_payload(session, name="Northern Lights"),
    )
    client.post(
        "/hotels",
        headers=headers(),
        json=hotel_payload(session, name="Southern Bay"),
    )

    response = client.get("/hotels?search=nOrTh", headers=headers())

    assert response.status_code == 200
    assert [hotel["name"] for hotel in response.json()["items"]] == ["Northern Lights"]


def test_hotels_combine_country_and_name_search(
    client: TestClient, session: Session
) -> None:
    canada_payload = hotel_payload(session, name="Ocean View", country_code="CA")
    japan_payload = hotel_payload(session, name="Ocean View", country_code="JP")
    client.post("/hotels", headers=headers(), json=canada_payload)
    client.post("/hotels", headers=headers(), json=japan_payload)

    response = client.get(
        f"/hotels?country_id={canada_payload['country_id']}&search=ocean",
        headers=headers(),
    )

    assert response.status_code == 200
    assert [hotel["country_id"] for hotel in response.json()["items"]] == [
        canada_payload["country_id"]
    ]


def test_hotels_search_returns_empty_result(
    client: TestClient, session: Session
) -> None:
    client.post(
        "/hotels",
        headers=headers(),
        json=hotel_payload(session, name="Maple Inn"),
    )

    response = client.get("/hotels?search=missing", headers=headers())

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0
