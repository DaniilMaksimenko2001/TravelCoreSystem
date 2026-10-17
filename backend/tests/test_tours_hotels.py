from collections.abc import Generator
from datetime import date, timedelta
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
from app.models.booking_model import Booking, BookingTraveler
from app.models.client_model import Client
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


def add_client(session: Session) -> int:
    client = Client(
        name="Tour",
        surname="Owner",
        email="tour-owner@example.com",
        phone="123",
        passport="TOUR-OWNER",
    )
    session.add(client)
    session.commit()
    return client.id


def tour_payload(country_id: int, **overrides: object) -> dict[str, object]:
    start_date = date.today() + timedelta(days=30)
    payload: dict[str, object] = {
        "name": "Test tour",
        "description": "Tour description",
        "country_id": country_id,
        "duration_days": 7,
        "base_price": "1299.90",
        "type": "hot",
        "seats_total": 10,
        "hot_until": date.today().isoformat(),
        "start_date": start_date.isoformat(),
        "end_date": (start_date + timedelta(days=7)).isoformat(),
    }
    payload.update(overrides)
    return payload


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
                    "type": "hot",
                    "seats_total": 10,
                    "hot_until": date.today().isoformat(),
                    "start_date": (date.today() + timedelta(days=30)).isoformat(),
                    "end_date": (date.today() + timedelta(days=37)).isoformat(),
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
                json=tour_payload(
                    999,
                    name="Unknown Country Tour",
                    duration_days=3,
                    base_price="500.00",
                ),
            )
            assert tour_response.status_code == 404
    finally:
        session.close()
        engine.dispose()


def test_catalog_reads_and_writes_allow_manager() -> None:
    session, engine = create_test_session()
    try:
        country_id = add_country(session)
        with TestClient(create_test_app(session)) as client:
            assert client.get("/tours").status_code == 401
            assert client.get("/tours", headers=headers("manager")).status_code == 200
            created = client.post(
                "/tours",
                headers=headers("manager"),
                json=tour_payload(country_id, name="Manager Tour"),
            )
            assert created.status_code == 201
    finally:
        session.close()
        engine.dispose()


def test_hot_and_custom_tours_filters_and_validation() -> None:
    session, engine = create_test_session()
    try:
        country_id = add_country(session)
        client_id = add_client(session)
        with TestClient(create_test_app(session)) as client:
            hot = client.post(
                "/tours",
                headers=headers(),
                json=tour_payload(country_id, name="Hot tour"),
            )
            custom_payload = tour_payload(
                country_id,
                name="Custom tour",
                type="custom",
                client_id=client_id,
                seats_total=None,
                hot_until=None,
            )
            custom = client.post("/tours", headers=headers(), json=custom_payload)
            assert hot.status_code == custom.status_code == 201
            for booking_status in (
                "draft",
                "awaiting_payment",
                "confirmed",
                "completed",
            ):
                booking = Booking(
                    organizer_client_id=client_id,
                    tour_id=hot.json()["id"],
                    status=booking_status,
                    current_step="tour",
                    total_price=0,
                    currency="RUB",
                )
                booking.travelers.append(BookingTraveler(client_id=client_id))
                session.add(booking)
            session.commit()
            hot_detail = client.get(
                f"/tours/{hot.json()['id']}", headers=headers()
            )
            assert hot_detail.json()["seats_available"] == 7
            assert custom.json()["client_id"] == client_id
            assert [
                item["type"]
                for item in client.get(
                    "/tours?hot_only=true", headers=headers()
                ).json()
            ] == ["hot"]
            assert client.get(
                f"/tours?type=custom&client_id={client_id}", headers=headers()
            ).json()[0]["id"] == custom.json()["id"]

            invalid_hot = client.post(
                "/tours",
                headers=headers(),
                json=tour_payload(country_id, client_id=client_id),
            )
            invalid_custom = client.post(
                "/tours",
                headers=headers(),
                json=tour_payload(
                    country_id,
                    type="custom",
                    client_id=client_id,
                    seats_total=1,
                    hot_until=None,
                ),
            )
            assert invalid_hot.status_code == invalid_custom.status_code == 422
    finally:
        session.close()
        engine.dispose()


def test_tour_legs_validation_replacement_and_booking_lock() -> None:
    session, engine = create_test_session()
    try:
        country_id = add_country(session)
        client_id = add_client(session)
        with TestClient(create_test_app(session)) as client:
            created = client.post(
                "/tours",
                headers=headers(),
                json=tour_payload(country_id, name="Legged tour"),
            )
            tour = created.json()
            start = date.fromisoformat(tour["start_date"])
            end = date.fromisoformat(tour["end_date"])
            first_stop = {
                "position": 1,
                "country_id": country_id,
                "city": "Banff",
                "arrive_date": start.isoformat(),
                "depart_date": (start + timedelta(days=2)).isoformat(),
            }
            valid = client.put(
                f"/tours/{tour['id']}/legs",
                headers=headers("manager"),
                json=[first_stop],
            )
            assert valid.status_code == 200
            assert [leg["position"] for leg in valid.json()["legs"]] == [1]
            assert client.get(
                f"/tours/{tour['id']}", headers=headers()
            ).json()["legs"][0]["city"] == "Banff"

            assert client.put(
                f"/tours/{tour['id']}/legs",
                headers=headers(),
                json=[{**first_stop, "position": 2}],
            ).status_code == 409
            assert client.put(
                f"/tours/{tour['id']}/legs",
                headers=headers(),
                json=[{**first_stop, "arrive_date": (start - timedelta(days=1)).isoformat()}],
            ).status_code == 409
            second_stop = {
                **first_stop,
                "position": 2,
                "city": "Jasper",
                "arrive_date": (start + timedelta(days=1)).isoformat(),
                "depart_date": (start + timedelta(days=3)).isoformat(),
            }
            assert client.put(
                f"/tours/{tour['id']}/legs",
                headers=headers(),
                json=[first_stop, second_stop],
            ).status_code == 409

            replacement = {
                **first_stop,
                "city": "Lake Louise",
                "arrive_date": (end - timedelta(days=2)).isoformat(),
                "depart_date": end.isoformat(),
            }
            replaced = client.put(
                f"/tours/{tour['id']}/legs",
                headers=headers(),
                json=[replacement],
            )
            assert replaced.status_code == 200
            assert replaced.json()["legs"][0]["city"] == "Lake Louise"

            session.add(
                Booking(
                    organizer_client_id=client_id,
                    tour_id=tour["id"],
                    status="draft",
                    current_step="tour",
                    total_price=0,
                    currency="RUB",
                )
            )
            session.commit()
            assert client.put(
                f"/tours/{tour['id']}/legs", headers=headers(), json=[]
            ).status_code == 409
    finally:
        session.close()
        engine.dispose()
