from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from reportlab.platypus import Paragraph, Table
from sqlalchemy import create_engine
from sqlalchemy.dialects import mssql
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.bookings import router as bookings_router
from app.api.payments import router as payments_router
from app.api.visa_cases import router as visa_cases_router
from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.core.exceptions import InvalidStateError
from app.core.settings import settings
from app.db.tables import Base
from app.models.booking_model import Booking, BookingStatusHistory, BookingTraveler
from app.models.client_model import Client
from app.models.country_model import Country
from app.models.hotel_model import Hotel
from app.models.tour_model import Tour, TourLeg
from app.models.user_model import User, UserRole
from app.models.visa_model import VisaCase, VisaCaseHistory, VisaDocument
from app.models.payment_model import (
    BookingCancellation,
    CancellationRule,
    Payment,
    PaymentRefund,
    PaymentWebhookEvent,
)
from app.schemas.flight_schema import ManualFlightCreate
from app.services.booking_service import BookingService
from app.services.document_service import DocumentService
from app.repositories.booking_repository import BookingRepository
from app.repositories.tour_repository import TourRepository
from app.schemas.visa_schema import (
    VisaCaseCreate,
    VisaCaseStatusUpdate,
    VisaCaseUpdate,
    VisaDocumentType,
)
from app.services.visa_service import LocalVisaDocumentStorage, VisaService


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
    created_at = datetime.now(timezone.utc).replace(tzinfo=None)
    country = Country(name="Canada", code="CA")
    testing_session.add(country)
    testing_session.flush()
    testing_session.add(
        Tour(
            name="Rockies",
            description=None,
            country_id=country.id,
            duration_days=7,
            base_price=Decimal("125.50"),
            is_active=True,
            type="hot",
            client_id=None,
            seats_total=10,
            hot_until=date.today() + timedelta(days=7),
            start_date=date.today() + timedelta(days=30),
            end_date=date.today() + timedelta(days=37),
        )
    )
    testing_session.add_all(
        [
            Client(
                name="Organizer",
                surname="One",
                email="organizer@example.com",
                phone="111",
                passport="ORG-1",
                created_at=created_at,
            ),
            Client(
                name="Traveler",
                surname="Two",
                email="traveler@example.com",
                phone="222",
                passport="TRV-2",
                created_at=created_at,
            ),
            Client(
                name="Traveler",
                surname="Three",
                email="traveler3@example.com",
                phone="333",
                passport="TRV-3",
                created_at=created_at,
            ),
        ]
    )
    actor = User(
        username="booking-manager",
        name="Booking",
        surname="Manager",
        email="booking-manager@example.com",
        password_hash="not-used-in-tests",
        role=UserRole.MANAGER,
        created_at=created_at,
        updated_at=created_at,
    )
    testing_session.add(actor)
    testing_session.commit()
    actor_user_id = actor.id
    testing_session.info["actor_user_id"] = actor_user_id
    try:
        yield testing_session
    finally:
        testing_session.close()
        engine.dispose()


@pytest.fixture
def client(session: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(bookings_router)
    app.include_router(payments_router)
    app.include_router(visa_cases_router)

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
        return SimpleNamespace(id=session.info["actor_user_id"], role=role)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user
    with TestClient(app) as test_client:
        yield test_client


def headers(role: str = "manager") -> dict[str, str]:
    return {"Authorization": f"Bearer {role}-token"}


def payload(session: Session, traveler_ids: list[int] | None = None) -> dict:
    organizer = session.query(Client).filter_by(passport="ORG-1").one()
    tour = session.query(Tour).one()
    return {
        "organizer_client_id": organizer.id,
        "tour_id": tour.id,
        "traveler_ids": traveler_ids or [],
    }


def traveler_id(session: Session, passport: str = "TRV-2") -> int:
    return session.query(Client).filter_by(passport=passport).one().id


def manual_flight_payload(
    session: Session,
    booking_id: int,
    *,
    traveler_index: int = 0,
    price: str = "10.00",
    segments: list[dict] | None = None,
) -> dict:
    booking = session.get(Booking, booking_id)
    assert booking is not None
    return {
        "traveler_id": booking.travelers[traveler_index].id,
        "segments": segments
        or [
            {
                "origin": "lhr",
                "destination": "jfk",
                "departure_at": "2030-01-01T10:00:00",
                "arrival_at": "2030-01-01T18:00:00",
                "carrier": "Test Air",
                "flight_number": "TA100",
            }
        ],
        "price": price,
        "currency": booking.currency,
    }


def create_usd_flight_booking(
    client: TestClient, session: Session, travelers: list[int] | None = None
) -> int:
    response = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, travelers or [traveler_id(session)]),
    )
    assert response.status_code == 201
    booking_id = response.json()["id"]
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.currency = "USD"
    for item in booking.items:
        item.currency = "USD"
    session.commit()
    return booking_id


def test_create_read_price_and_status_history(
    client: TestClient, session: Session
) -> None:
    response = client.post(
        "/bookings",
        headers=headers(),
        json={**payload(session, [traveler_id(session)]), "total_price": "0.01"},
    )
    assert response.status_code == 422

    response = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, [traveler_id(session)]),
    )
    assert response.status_code == 201
    booking = response.json()
    assert booking["status"] == "draft"
    assert booking["current_step"] == "tour"
    assert booking["total_price"] == "125.50"
    assert booking["travelers"][0]["client_id"] == traveler_id(session)
    assert booking["organizer_client_id"] != booking["travelers"][0]["client_id"]
    assert booking["items"][0]["quantity"] == 1
    assert booking["items"][0]["line_total"] == "125.50"

    fetched = client.get(f"/bookings/{booking['id']}", headers=headers())
    assert fetched.status_code == 200
    assert fetched.json()["organizer_client_id"] == payload(session)["organizer_client_id"]
    history = client.get(f"/bookings/{booking['id']}/history", headers=headers())
    assert history.status_code == 200
    assert [(entry["old_status"], entry["new_status"]) for entry in history.json()] == [
        (None, "draft")
    ]
    assert history.json()[0]["actor_user_id"] is not None


def test_add_and_list_manual_flight(client: TestClient, session: Session) -> None:
    booking_id = create_usd_flight_booking(client, session)
    response = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id, price="320.00"),
    )
    assert response.status_code == 200
    booking = response.json()
    assert booking["total_price"] == "445.50"
    flight_item = next(item for item in booking["items"] if item["item_type"] == "flight")
    assert flight_item["traveler_id"] == booking["travelers"][0]["id"]
    assert flight_item["quantity"] == 1
    assert flight_item["line_total"] == "320.00"
    snapshot = flight_item["flight_snapshot"]
    assert snapshot["provider"] == "manual"
    assert snapshot["offer_id"]
    assert snapshot["flight_numbers"] == ["TA100"]
    assert len(snapshot["itineraries"][0]["segments"]) == 1
    assert snapshot["itineraries"][0]["departure_at"] == "2030-01-01T10:00:00"
    assert snapshot["itineraries"][0]["arrival_at"] == "2030-01-01T18:00:00"

    listed = client.get(
        f"/bookings/{booking_id}/flights", headers=headers()
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["flight_snapshot"]["itineraries"][0]["origin"] == "LHR"
    history = client.get(f"/bookings/{booking_id}/history", headers=headers())
    assert any("Flight added:" in (entry["reason"] or "") for entry in history.json())


def test_flight_time_inputs_are_required_and_validated(
    client: TestClient, session: Session
) -> None:
    booking_id = create_usd_flight_booking(client, session)
    invalid_manual_cases = []
    missing_departure = manual_flight_payload(session, booking_id)
    del missing_departure["segments"][0]["departure_at"]
    invalid_manual_cases.append(missing_departure)
    missing_arrival = manual_flight_payload(session, booking_id)
    del missing_arrival["segments"][0]["arrival_at"]
    invalid_manual_cases.append(missing_arrival)
    reversed_times = manual_flight_payload(
        session,
        booking_id,
        segments=[
            {
                "origin": "LHR",
                "destination": "JFK",
                "departure_at": "2030-01-01T18:00:00",
                "arrival_at": "2030-01-01T10:00:00",
                "carrier": "Test Air",
            }
        ],
    )
    invalid_manual_cases.append(reversed_times)
    invalid_iata = manual_flight_payload(session, booking_id)
    invalid_iata["segments"][0]["origin"] = "L1"
    invalid_manual_cases.append(invalid_iata)
    extra_field = manual_flight_payload(session, booking_id)
    extra_field["provider"] = "manual"
    invalid_manual_cases.append(extra_field)
    extra_segment_field = manual_flight_payload(session, booking_id)
    extra_segment_field["segments"][0]["provider"] = "manual"
    invalid_manual_cases.append(extra_segment_field)
    nonpositive_price = manual_flight_payload(session, booking_id, price="0.00")
    invalid_manual_cases.append(nonpositive_price)
    invalid_currency = manual_flight_payload(session, booking_id)
    invalid_currency["currency"] = "US1"
    invalid_manual_cases.append(invalid_currency)
    too_many_segments = manual_flight_payload(session, booking_id)
    too_many_segments["segments"] *= 5
    invalid_manual_cases.append(too_many_segments)
    for invalid_data in invalid_manual_cases:
        assert client.post(
            f"/bookings/{booking_id}/flights/manual",
            headers=headers(),
            json=invalid_data,
        ).status_code == 422


def test_manual_flight_addition_is_local_and_bound_to_traveler(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id = create_usd_flight_booking(client, session)

    async def reject_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("manual flight creation must not make HTTP requests")

    monkeypatch.setattr(httpx.AsyncClient, "request", reject_network)
    response = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id, price="45.00"),
    )
    assert response.status_code == 200
    booking = response.json()
    flight = next(item for item in booking["items"] if item["item_type"] == "flight")
    assert flight["traveler_id"] == booking["travelers"][0]["id"]
    assert flight["flight_snapshot"]["provider"] == "manual"
    assert flight["flight_snapshot"]["itineraries"][0]["origin"] == "LHR"
    assert flight["flight_snapshot"]["itineraries"][0]["departure_at"] == "2030-01-01T10:00:00"
    assert flight["flight_snapshot"]["itineraries"][0]["arrival_at"] == "2030-01-01T18:00:00"
    assert flight["line_total"] == "45.00"
    assert booking["total_price"] == "170.50"


def test_manual_flight_rejects_invalid_traveler_role_and_state(
    client: TestClient,
    session: Session,
) -> None:
    booking_id = create_usd_flight_booking(client, session)
    manual = manual_flight_payload(session, booking_id)

    assert client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers("viewer"),
        json=manual,
    ).status_code == 403

    missing_traveler = dict(manual, traveler_id=99999)
    assert client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=missing_traveler,
    ).status_code == 404

    other_booking = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, [traveler_id(session, "TRV-3")]),
    ).json()
    foreign_traveler = dict(
        manual, traveler_id=other_booking["travelers"][0]["id"]
    )
    assert client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=foreign_traveler,
    ).status_code == 404

    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.status = "confirmed"
    session.commit()
    assert client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual,
    ).status_code == 409


def test_manual_flight_openapi_declares_error_responses(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/bookings/{booking_id}/flights/manual"]["post"][
        "responses"
    ]
    assert {"403", "404", "409", "422"}.issubset(responses)


def test_manual_flight_rejects_non_draft_and_mixed_currency(
    client: TestClient, session: Session
) -> None:
    booking_id = create_usd_flight_booking(client, session)
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.status = "confirmed"
    session.commit()
    response = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id),
    )
    assert response.status_code == 409
    booking.status = "draft"
    session.commit()

    wrong_currency = manual_flight_payload(session, booking_id)
    wrong_currency["currency"] = "EUR"
    mismatch = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=wrong_currency,
    )
    assert mismatch.status_code == 409


def test_flight_total_is_sum_of_individual_traveler_tickets(
    client: TestClient, session: Session
) -> None:
    booking_id = client.post(
        "/bookings",
        headers=headers(),
        json=payload(
            session, [traveler_id(session), traveler_id(session, "TRV-3")]
        ),
    ).json()["id"]
    first = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(
            session, booking_id, traveler_index=0, price="10.00"
        ),
    )
    second = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(
            session, booking_id, traveler_index=0, price="20.00"
        ),
    )
    third = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(
            session, booking_id, traveler_index=1, price="30.00"
        ),
    )
    assert first.status_code == second.status_code == third.status_code == 200
    assert third.json()["total_price"] == "311.00"
    assert [
        item["traveler_id"]
        for item in third.json()["items"]
        if item["item_type"] == "flight"
    ] == [
        third.json()["travelers"][0]["id"],
        third.json()["travelers"][0]["id"],
        third.json()["travelers"][1]["id"],
    ]


def test_booking_flight_limit_and_delete_free_slot(
    client: TestClient, session: Session
) -> None:
    booking_id = create_usd_flight_booking(
        client,
        session,
        [traveler_id(session), traveler_id(session, "TRV-3")],
    )
    booking = None
    for index in range(10):
        response = client.post(
            f"/bookings/{booking_id}/flights/manual",
            headers=headers(),
            json=manual_flight_payload(
                session,
                booking_id,
                traveler_index=index % 2,
                price="1.00",
            ),
        )
        assert response.status_code == 200
        booking = response.json()

    assert booking["max_flights"] == 10
    flights = [item for item in booking["items"] if item["item_type"] == "flight"]
    assert len(flights) == 10
    overflow = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id),
    )
    assert overflow.status_code == 409
    assert overflow.json()["detail"] == "В бронировании может быть не более 10 перелётов"

    removed = client.delete(
        f"/bookings/{booking_id}/flights/{flights[-1]['id']}",
        headers=headers(),
    )
    assert removed.status_code == 200
    expected_total_after_delete = Decimal(booking["total_price"]) - Decimal("1.00")
    assert Decimal(removed.json()["total_price"]) == expected_total_after_delete
    after_delete = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id),
    )
    assert after_delete.status_code == 200
    assert len(
        [
            item
            for item in after_delete.json()["items"]
            if item["item_type"] == "flight"
        ]
    ) == 10


def test_remove_flight_recalculates_total_and_preserves_hotel_total(
    client: TestClient, session: Session
) -> None:
    booking_id = create_usd_flight_booking(client, session)
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.departure_date = date.today() + timedelta(days=30)
    booking.return_date = date.today() + timedelta(days=37)
    hotel = Hotel(
        country_id=session.query(Country).one().id,
        city="Calgary",
        name="Flight Test Hotel",
        stars=4,
        price_per_night=Decimal("80.00"),
        is_active=True,
    )
    session.add(hotel)
    session.commit()
    hotel_response = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": booking.departure_date.isoformat(),
            "check_out": (booking.departure_date + timedelta(days=2)).isoformat(),
            "rooms": 1,
        },
    )
    assert hotel_response.status_code == 200
    before_flight = hotel_response.json()["total_price"]
    with_flight = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id, price="320.00"),
    )
    assert with_flight.status_code == 200
    flight_item_id = next(
        item["id"]
        for item in with_flight.json()["items"]
        if item["item_type"] == "flight"
    )
    assert with_flight.json()["total_price"] == "605.50"

    removed = client.delete(
        f"/bookings/{booking_id}/flights/{flight_item_id}", headers=headers()
    )
    assert removed.status_code == 200
    assert removed.json()["total_price"] == before_flight
    assert [item["item_type"] for item in removed.json()["items"]] == [
        "tour",
        "hotel",
    ]


def test_manual_flight_price_is_not_multiplied_and_payment_step_is_allowed(
    client: TestClient, session: Session
) -> None:
    booking_id = create_usd_flight_booking(
        client, session, [traveler_id(session), traveler_id(session, "TRV-3")]
    )
    added = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id, price="500.00"),
    )
    assert added.status_code == 200
    assert added.json()["total_price"] == "751.00"
    flight = next(
        item for item in added.json()["items"] if item["item_type"] == "flight"
    )
    assert flight["quantity"] == 1
    assert flight["line_total"] == "500.00"

    for step in ("travelers", "hotels", "flights", "visa", "review", "payment"):
        response = client.put(
            f"/bookings/{booking_id}",
            headers=headers(),
            json={"current_step": step},
        )
        assert response.status_code == 200


def test_selected_flight_locks_travelers_but_not_booking_dates(
    client: TestClient, session: Session
) -> None:
    booking_id = create_usd_flight_booking(client, session)
    added = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id),
    )
    assert added.status_code == 200

    add_traveler = client.post(
        f"/bookings/{booking_id}/travelers",
        headers=headers(),
        json={"client_id": traveler_id(session, "TRV-3")},
    )
    assert add_traveler.status_code == 409
    remove_traveler = client.delete(
        f"/bookings/{booking_id}/travelers/{traveler_id(session)}",
        headers=headers(),
    )
    assert remove_traveler.status_code == 409
    change_dates = client.put(
        f"/bookings/{booking_id}",
        headers=headers(),
        json={"departure_date": (date.today() + timedelta(days=35)).isoformat()},
    )
    assert change_dates.status_code == 200

    flight_item_id = next(
        item["id"] for item in added.json()["items"] if item["item_type"] == "flight"
    )
    assert client.delete(
        f"/bookings/{booking_id}/flights/{flight_item_id}",
        headers=headers(),
    ).status_code == 200
    assert client.post(
        f"/bookings/{booking_id}/travelers",
        headers=headers(),
        json={"client_id": traveler_id(session, "TRV-3")},
    ).status_code == 200


def test_flight_addition_rolls_back_if_history_write_fails(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id = create_usd_flight_booking(client, session)
    service = BookingService(session)

    def fail_history(*args: object, **kwargs: object) -> None:
        raise RuntimeError("history insert failed")

    monkeypatch.setattr(service, "_record_status", fail_history)
    with pytest.raises(RuntimeError, match="history insert failed"):
        service._add_manual_flight_sync(
            booking_id,
            ManualFlightCreate.model_validate(
                manual_flight_payload(session, booking_id)
            ),
            None,
        )
    session.expire_all()
    booking = session.get(Booking, booking_id)
    assert booking is not None
    assert booking.total_price == Decimal("125.50")
    assert not any(item.item_type == "flight" for item in booking.items)


def test_flight_repository_uses_sql_server_update_lock_for_booking_row() -> None:
    class CapturedResult:
        @staticmethod
        def one_or_none() -> None:
            return None

    class CapturedSession:
        statement = None

        def scalars(self, statement: object) -> CapturedResult:
            self.statement = statement
            return CapturedResult()

    captured = CapturedSession()
    assert BookingRepository(captured).get_for_update(42) is None  # type: ignore[arg-type]
    statement = captured.statement
    assert statement is not None
    sql = str(statement.compile(dialect=mssql.dialect()))
    assert "WITH (UPDLOCK, ROWLOCK)" in sql


def test_create_validates_organizer_tour_and_active_state(
    client: TestClient, session: Session
) -> None:
    invalid_organizer = payload(session)
    invalid_organizer["organizer_client_id"] = 999
    assert client.post(
        "/bookings", headers=headers(), json=invalid_organizer
    ).status_code == 404

    invalid_tour = payload(session)
    invalid_tour["tour_id"] = 999
    assert client.post(
        "/bookings", headers=headers(), json=invalid_tour
    ).status_code == 404

    tour = session.query(Tour).one()
    tour.is_active = False
    session.commit()
    unavailable = client.post(
        "/bookings", headers=headers(), json=payload(session)
    )
    assert unavailable.status_code == 409


def test_traveler_validation_duplicates_and_server_price(
    client: TestClient, session: Session
) -> None:
    created = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, [traveler_id(session)]),
    )
    booking_id = created.json()["id"]
    assert created.json()["total_price"] == "125.50"

    duplicate_in_request = payload(
        session, [traveler_id(session), traveler_id(session)]
    )
    assert client.post(
        "/bookings", headers=headers(), json=duplicate_in_request
    ).status_code == 422
    assert client.post(
        f"/bookings/{booking_id}/travelers",
        headers=headers(),
        json={"client_id": 999},
    ).status_code == 404
    assert client.post(
        f"/bookings/{booking_id}/travelers",
        headers=headers(),
        json={"client_id": traveler_id(session)},
    ).status_code == 409

    second_traveler = traveler_id(session, "TRV-3")
    added = client.post(
        f"/bookings/{booking_id}/travelers",
        headers=headers(),
        json={"client_id": second_traveler},
    )
    assert added.status_code == 200
    assert added.json()["total_price"] == "251.00"
    assert added.json()["items"][0]["quantity"] == 2

    removed = client.delete(
        f"/bookings/{booking_id}/travelers/{second_traveler}",
        headers=headers(),
    )
    assert removed.status_code == 200
    assert removed.json()["total_price"] == "125.50"


def test_suspension_resume_gate_price_confirmation_and_saved_step(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, [traveler_id(session)]),
    )
    booking_id = created.json()["id"]
    moved = client.put(
        f"/bookings/{booking_id}",
        headers=headers(),
        json={"current_step": "travelers"},
    )
    assert moved.status_code == 200

    suspended = client.post(
        f"/bookings/{booking_id}/suspend",
        headers=headers(),
        json={"reason": "Visa appointment pending"},
    )
    assert suspended.status_code == 200
    assert suspended.json()["status"] == "visa_pending"
    assert suspended.json()["current_step"] == "travelers"
    assert suspended.json()["suspension_reason"] == "Visa appointment pending"
    assert suspended.json()["suspended_at"]

    blocked_resume = client.post(
        f"/bookings/{booking_id}/resume", headers=headers(), json={}
    )
    assert blocked_resume.status_code == 409
    assert "Visa review is not complete" in blocked_resume.json()["detail"]

    tour = session.query(Tour).one()
    tour.base_price = Decimal("150.00")
    session.commit()
    changed_price = client.post(
        f"/bookings/{booking_id}/resume", headers=headers(), json={}
    )
    assert changed_price.status_code == 409
    assert changed_price.json()["detail"]["price_changed"] is True
    assert changed_price.json()["detail"]["previous_total_price"] == "125.50"
    assert changed_price.json()["detail"]["current_total_price"] == "150.00"

    monkeypatch.setattr(
        BookingService,
        "_visa_clearance_satisfied",
        staticmethod(lambda booking: True),
    )
    resumed = client.post(
        f"/bookings/{booking_id}/resume",
        headers=headers(),
        json={"expected_total_price": "150.00"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "draft"
    assert resumed.json()["current_step"] == "travelers"
    assert resumed.json()["total_price"] == "150.00"
    assert resumed.json()["resume_count"] == 1
    assert resumed.json()["resumed_at"]

    history = client.get(f"/bookings/{booking_id}/history", headers=headers())
    assert [(entry["old_status"], entry["new_status"]) for entry in history.json()] == [
        (None, "draft"),
        ("draft", "visa_pending"),
        ("visa_pending", "draft"),
    ]


def test_step_status_and_cancellation_transitions(
    client: TestClient, session: Session
) -> None:
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, [traveler_id(session)]),
    ).json()
    booking_id = booking["id"]

    assert client.put(
        f"/bookings/{booking_id}",
        headers=headers(),
        json={"current_step": "payment"},
    ).status_code == 409
    assert client.put(
        f"/bookings/{booking_id}",
        headers=headers(),
        json={"status": "confirmed"},
    ).status_code == 422
    assert client.post(
        f"/bookings/{booking_id}/suspend",
        headers=headers(),
        json={"reason": "   "},
    ).status_code == 422

    cancelled = client.post(
        f"/bookings/{booking_id}/cancel",
        headers=headers(),
        json={"reason": "Customer request"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    history_count = session.query(BookingStatusHistory).filter_by(
        booking_id=booking_id
    ).count()
    assert client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    ).status_code == 200
    assert session.query(BookingCancellation).filter_by(booking_id=booking_id).count() == 1
    assert (
        session.query(BookingStatusHistory).filter_by(booking_id=booking_id).count()
        == history_count
    )


def test_booking_access_and_list_filters(
    client: TestClient, session: Session
) -> None:
    assert client.get("/bookings").status_code == 401
    created = client.post(
        "/bookings", headers=headers("admin"), json=payload(session)
    )
    assert created.status_code == 201
    booking = created.json()
    empty_booking = client.post(
        "/bookings", headers=headers(), json=payload(session)
    ).json()
    assert empty_booking["travelers"] == []
    assert empty_booking["total_price"] == "0.00"
    assert client.get(
        f"/bookings?status=draft&organizer_client_id={booking['organizer_client_id']}",
        headers=headers("manager"),
    ).json()[0]["organizer_client_id"] == booking["organizer_client_id"]
    assert client.get("/bookings/999", headers=headers()).status_code == 404
    assert client.get(
        "/bookings", headers={"Authorization": "Bearer viewer-token"}
    ).status_code == 403


def test_booking_date_validation_and_resume_rechecks_dates(
    client: TestClient, session: Session
) -> None:
    departure = date.today() - timedelta(days=1)
    invalid_range = {
        **payload(session),
        "departure_date": date.today().isoformat(),
        "return_date": departure.isoformat(),
    }
    assert client.post(
        "/bookings", headers=headers(), json=invalid_range
    ).status_code == 422

    expired_date_booking = {
        **payload(session, [traveler_id(session)]),
        "departure_date": departure.isoformat(),
    }
    created = client.post(
        "/bookings", headers=headers(), json=expired_date_booking
    )
    assert created.status_code == 201
    booking_id = created.json()["id"]
    assert client.post(
        f"/bookings/{booking_id}/suspend",
        headers=headers(),
        json={"reason": "Visa process"},
    ).status_code == 200

    resume = client.post(
        f"/bookings/{booking_id}/resume", headers=headers(), json={}
    )
    assert resume.status_code == 409
    assert "departure date has passed" in resume.json()["detail"]


def create_hotel(
    session: Session,
    *,
    name: str = "Lakeside",
    price_per_night: str = "100.00",
    is_active: bool = True,
) -> Hotel:
    country = session.query(Country).one()
    hotel = Hotel(
        country_id=country.id,
        city="Banff",
        name=name,
        stars=4,
        price_per_night=Decimal(price_per_night),
        is_active=is_active,
    )
    session.add(hotel)
    session.commit()
    return hotel


def booking_with_tour_dates(
    session: Session, traveler_ids: list[int] | None = None
) -> dict:
    data = payload(session, traveler_ids)
    data["departure_date"] = "2026-12-10"
    data["return_date"] = "2026-12-20"
    return data


def test_hotel_stays_calculate_and_update_total_price(
    client: TestClient, session: Session
) -> None:
    hotel = create_hotel(session, price_per_night="125.25")
    created = client.post(
        "/bookings",
        headers=headers(),
        json=booking_with_tour_dates(session, [traveler_id(session)]),
    )
    assert created.status_code == 201
    booking_id = created.json()["id"]
    assert created.json()["total_price"] == "125.50"

    added = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-13",
            "rooms": 2,
        },
    )
    assert added.status_code == 200
    booking = added.json()
    assert booking["total_price"] == "877.00"
    hotel_item = next(item for item in booking["items"] if item["item_type"] == "hotel")
    assert hotel_item["hotel_id"] == hotel.id
    assert hotel_item["unit_price"] == "125.25"
    assert hotel_item["line_total"] == "751.50"
    assert hotel_item["rooms"] == 2

    second_traveler = traveler_id(session, "TRV-3")
    with_more_travelers = client.post(
        f"/bookings/{booking_id}/travelers",
        headers=headers(),
        json={"client_id": second_traveler},
    )
    assert with_more_travelers.status_code == 200
    assert with_more_travelers.json()["total_price"] == "1002.50"
    assert next(
        item
        for item in with_more_travelers.json()["items"]
        if item["item_type"] == "hotel"
    )["line_total"] == "751.50"

    with_fewer_travelers = client.delete(
        f"/bookings/{booking_id}/travelers/{second_traveler}",
        headers=headers(),
    )
    assert with_fewer_travelers.status_code == 200
    assert with_fewer_travelers.json()["total_price"] == "877.00"

    removed = client.delete(
        f"/bookings/{booking_id}/hotels/{hotel_item['id']}", headers=headers()
    )
    assert removed.status_code == 200
    assert removed.json()["total_price"] == "125.50"
    assert [item["item_type"] for item in removed.json()["items"]] == ["tour"]
    history = client.get(f"/bookings/{booking_id}/history", headers=headers()).json()
    hotel_events = [
        item for item in history if "Hotel " in (item["reason"] or "")
    ]
    assert len(hotel_events) == 2
    assert hotel_events[0]["actor_user_id"] == session.info["actor_user_id"]
    assert "Hotel added" in hotel_events[0]["reason"]
    assert "Hotel removed" in hotel_events[1]["reason"]


def test_booking_date_update_cannot_exclude_selected_hotel(
    client: TestClient, session: Session
) -> None:
    hotel = create_hotel(session)
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=booking_with_tour_dates(session, [traveler_id(session)]),
    ).json()
    booking_id = booking["id"]
    assert client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-12",
            "check_out": "2026-12-14",
        },
    ).status_code == 200

    changed_dates = client.put(
        f"/bookings/{booking_id}",
        headers=headers(),
        json={"return_date": "2026-12-13"},
    )
    assert changed_dates.status_code == 409


def test_multiple_hotel_stays_allow_checkout_day_and_warn_for_gaps(
    client: TestClient, session: Session
) -> None:
    first_hotel = create_hotel(session, name="First Hotel", price_per_night="100.00")
    second_hotel = create_hotel(session, name="Second Hotel", price_per_night="200.00")
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=booking_with_tour_dates(session, [traveler_id(session)]),
    ).json()
    booking_id = booking["id"]

    first = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": first_hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
        },
    )
    assert first.status_code == 200
    assert first.json()["warnings"] == []

    adjoining = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": second_hotel.id,
            "check_in": "2026-12-12",
            "check_out": "2026-12-15",
        },
    )
    assert adjoining.status_code == 200
    assert adjoining.json()["warnings"] == []
    assert len([i for i in adjoining.json()["items"] if i["item_type"] == "hotel"]) == 2

    gap = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": first_hotel.id,
            "check_in": "2026-12-17",
            "check_out": "2026-12-20",
        },
    )
    assert gap.status_code == 200
    assert len(gap.json()["warnings"]) == 1
    assert "2026-12-15 to 2026-12-17" in gap.json()["warnings"][0]


def test_hotel_period_validation_overlap_and_availability(
    client: TestClient, session: Session
) -> None:
    hotel = create_hotel(session)
    inactive_hotel = create_hotel(
        session, name="Inactive", is_active=False
    )
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=booking_with_tour_dates(session, [traveler_id(session)]),
    ).json()
    booking_id = booking["id"]

    invalid_dates = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-12",
            "check_out": "2026-12-12",
        },
    )
    assert invalid_dates.status_code == 422
    invalid_rooms = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
            "rooms": 0,
        },
    )
    assert invalid_rooms.status_code == 422
    assert client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": inactive_hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
        },
    ).status_code == 409

    assert client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-09",
            "check_out": "2026-12-11",
        },
    ).status_code == 409
    assert client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-19",
            "check_out": "2026-12-21",
        },
    ).status_code == 409

    assert client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-14",
        },
    ).status_code == 200
    overlapping = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-13",
            "check_out": "2026-12-15",
        },
    )
    assert overlapping.status_code == 409


def test_hotel_booking_rejects_client_price_or_status_and_non_draft(
    client: TestClient, session: Session
) -> None:
    hotel = create_hotel(session)
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=booking_with_tour_dates(session, [traveler_id(session)]),
    ).json()
    booking_id = booking["id"]

    invalid_client_pricing = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
            "unit_price": "0.01",
            "total_price": "0.01",
            "status": "confirmed",
        },
    )
    assert invalid_client_pricing.status_code == 422

    suspended = client.post(
        f"/bookings/{booking_id}/suspend",
        headers=headers(),
        json={"reason": "Pause for visa"},
    )
    assert suspended.status_code == 200
    unavailable_state = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
        },
    )
    assert unavailable_state.status_code == 409


def test_custom_tour_owner_and_expired_hot_tour_rules(
    client: TestClient, session: Session
) -> None:
    organizer = session.query(Client).filter_by(passport="ORG-1").one()
    other_client_id = traveler_id(session)
    country_id = session.query(Country).one().id
    start = date.today() + timedelta(days=30)
    custom_tour = Tour(
        name="Private tour",
        country_id=country_id,
        duration_days=3,
        base_price=Decimal("100.00"),
        is_active=True,
        type="custom",
        client_id=organizer.id,
        seats_total=None,
        hot_until=None,
        start_date=start,
        end_date=start + timedelta(days=3),
    )
    session.add(custom_tour)
    session.commit()
    custom_payload = {
        "organizer_client_id": organizer.id,
        "tour_id": custom_tour.id,
        "traveler_ids": [],
    }
    assert client.post(
        "/bookings", headers=headers(), json=custom_payload
    ).status_code == 201
    assert client.post(
        "/bookings",
        headers=headers(),
        json={**custom_payload, "organizer_client_id": other_client_id},
    ).status_code == 409

    hot_tour = session.query(Tour).filter_by(type="hot").one()
    hot_tour.hot_until = date.today() - timedelta(days=1)
    session.commit()
    hot_payload = {
        "organizer_client_id": organizer.id,
        "tour_id": hot_tour.id,
        "traveler_ids": [],
    }
    assert client.post(
        "/bookings", headers=headers(), json=hot_payload
    ).status_code == 409


def test_hot_tour_seat_counting_and_traveler_capacity(
    client: TestClient, session: Session
) -> None:
    tour = session.query(Tour).one()
    tour.seats_total = 10
    organizer_id = session.query(Client).filter_by(passport="ORG-1").one().id
    traveler_ids = [
        traveler_id(session, "TRV-2"),
        traveler_id(session, "TRV-3"),
    ]
    for booking_status in ("draft", "awaiting_payment", "confirmed", "completed"):
        booking = Booking(
            organizer_client_id=organizer_id,
            tour_id=tour.id,
            status=booking_status,
            current_step="tour",
            total_price=Decimal("0.00"),
            currency="RUB",
        )
        booking.travelers.append(
            BookingTraveler(client_id=traveler_ids[0 if booking_status == "draft" else 1])
        )
        session.add(booking)
    session.commit()
    assert TourRepository(session).seats_available(tour) == 7

    tour.seats_total = 1
    existing = Booking(
        organizer_client_id=organizer_id,
        tour_id=tour.id,
        status="confirmed",
        current_step="tour",
        total_price=Decimal("0.00"),
        currency="RUB",
    )
    existing.travelers.append(BookingTraveler(client_id=traveler_ids[0]))
    session.add(existing)
    session.commit()
    created = client.post(
        "/bookings", headers=headers(), json=payload(session)
    )
    assert created.status_code == 201
    assert client.post(
        f"/bookings/{created.json()['id']}/travelers",
        headers=headers(),
        json={"client_id": traveler_ids[1]},
    ).status_code == 409


def test_hotel_location_warning_for_tour_stop_mismatch(
    client: TestClient, session: Session
) -> None:
    tour = session.query(Tour).one()
    country_id = session.query(Country).one().id
    session.add(
        TourLeg(
            tour_id=tour.id,
            position=1,
            country_id=country_id,
            city="Jasper",
            arrive_date=date(2026, 12, 10),
            depart_date=date(2026, 12, 20),
        )
    )
    session.commit()
    hotel = create_hotel(session)
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=booking_with_tour_dates(session, [traveler_id(session)]),
    ).json()
    added = client.post(
        f"/bookings/{booking['id']}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
        },
    )
    assert added.status_code == 200
    assert any("location does not match" in warning for warning in added.json()["warnings"])


def create_visa_case(
    client: TestClient,
    session: Session,
    *,
    passport: str = "TRV-2",
    country_id: int | None = None,
) -> dict:
    departure = date.today() + timedelta(days=30)
    booking_data = booking_with_tour_dates(
        session, [traveler_id(session, passport)]
    )
    booking_data["departure_date"] = departure.isoformat()
    booking_data["return_date"] = (departure + timedelta(days=7)).isoformat()
    booking = client.post(
        "/bookings",
        headers=headers(),
        json=booking_data,
    )
    assert booking.status_code == 201
    booking_traveler_id = (
        session.query(BookingTraveler)
        .filter_by(
            booking_id=booking.json()["id"],
            client_id=traveler_id(session, passport),
        )
        .one()
        .id
    )
    country_id = country_id or session.query(Country).one().id
    response = client.post(
        "/visa-cases",
        headers=headers(),
        json={
            "booking_traveler_id": booking_traveler_id,
            "country_id": country_id,
        },
    )
    assert response.status_code == 201
    return {"booking": booking.json(), "case": response.json()}


def test_visa_case_creation_read_filter_and_duplicate_guard(
    client: TestClient, session: Session
) -> None:
    created = create_visa_case(client, session)
    case_id = created["case"]["id"]
    assert created["case"]["status"] == "not_started"
    assert created["case"]["visa_required"] is None

    fetched = client.get(f"/visa-cases/{case_id}", headers=headers())
    assert fetched.status_code == 200
    assert fetched.json()["id"] == case_id

    filtered = client.get(
        "/visa-cases",
        headers=headers(),
        params={
            "booking_id": created["booking"]["id"],
            "booking_traveler_id": created["case"]["booking_traveler_id"],
            "country_id": created["case"]["country_id"],
            "status": "not_started",
        },
    )
    assert filtered.status_code == 200
    assert [entry["id"] for entry in filtered.json()] == [case_id]
    assert client.post(
        "/visa-cases",
        headers=headers(),
        json={
            "booking_traveler_id": created["case"]["booking_traveler_id"],
            "country_id": created["case"]["country_id"],
        },
    ).status_code == 409
    assert client.get("/visa-cases?booking_id=9999", headers=headers()).status_code == 404

    second_country = Country(name="Mexico", code="MX")
    session.add(second_country)
    tour = session.query(Tour).one()
    session.add(
        TourLeg(
            tour_id=tour.id,
            position=1,
            country_id=second_country.id,
            city="Mexico City",
            arrive_date=tour.start_date + timedelta(days=1),
            depart_date=tour.start_date + timedelta(days=3),
        )
    )
    session.commit()
    second_country_case = client.post(
        "/visa-cases",
        headers=headers(),
        json={
            "booking_traveler_id": created["case"]["booking_traveler_id"],
            "country_id": second_country.id,
        },
    )
    assert second_country_case.status_code == 201


def test_visa_case_validates_traveler_country_and_auth(
    client: TestClient, session: Session
) -> None:
    created = create_visa_case(client, session)
    unrelated = Country(name="Unrelated destination", code="ZZ")
    session.add(unrelated)
    session.commit()
    wrong_country = client.post(
        "/visa-cases",
        headers=headers(),
        json={
            "booking_traveler_id": created["case"]["booking_traveler_id"],
            "country_id": unrelated.id,
        },
    )
    assert wrong_country.status_code == 422
    assert client.post(
        "/visa-cases",
        headers=headers(),
        json={"booking_traveler_id": 9999, "country_id": created["case"]["country_id"]},
    ).status_code == 404
    assert client.get("/visa-cases").status_code == 401
    assert client.get("/visa-cases", headers=headers("viewer")).status_code == 403


def test_visa_case_status_transitions_require_explicit_requirement_and_audit(
    client: TestClient, session: Session
) -> None:
    created = create_visa_case(client, session)
    case_id = created["case"]["id"]
    before_decision = client.post(
        f"/visa-cases/{case_id}/status",
        headers=headers(),
        json={"status": "documents_required"},
    )
    assert before_decision.status_code == 409
    status_via_patch = client.patch(
        f"/visa-cases/{case_id}",
        headers=headers(),
        json={"status": "approved"},
    )
    assert status_via_patch.status_code == 422
    null_requirement = client.patch(
        f"/visa-cases/{case_id}",
        headers=headers(),
        json={"visa_required": None},
    )
    assert null_requirement.status_code == 422
    updated = client.patch(
        f"/visa-cases/{case_id}",
        headers=headers(),
        json={"visa_required": True, "manager_comment": "Consulate check required"},
    )
    assert updated.status_code == 200
    for state in (
        "documents_required",
        "documents_review",
        "ready_to_submit",
        "submitted",
        "under_review",
        "approved",
    ):
        transitioned = client.post(
            f"/visa-cases/{case_id}/status",
            headers=headers(),
            json={"status": state, "comment": f"Moved to {state}"},
        )
        assert transitioned.status_code == 200
    forbidden = client.post(
        f"/visa-cases/{case_id}/status",
        headers=headers(),
        json={"status": "not_started"},
    )
    assert forbidden.status_code == 409
    history = client.get(
        f"/visa-cases/{case_id}/history", headers=headers()
    )
    assert history.status_code == 200
    entries = history.json()
    assert [entry["action"] for entry in entries][:2] == ["created", "updated"]
    assert entries[-1]["old_status"] == "under_review"
    assert entries[-1]["new_status"] == "approved"
    assert entries[-1]["user_id"] is not None


def test_visa_history_and_status_rollback_together(
    session: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = create_visa_case(client, session)
    case_id = created["case"]["id"]
    client.patch(
        f"/visa-cases/{case_id}",
        headers=headers(),
        json={"visa_required": True},
    )
    service = VisaService(session)

    def fail_record(*args: object, **kwargs: object) -> None:
        raise RuntimeError("history persistence failed")

    monkeypatch.setattr(service, "_record", fail_record)
    with pytest.raises(RuntimeError, match="history persistence failed"):
        service._change_status_sync(
            case_id,
            VisaCaseStatusUpdate(status="documents_required"),
            session.info["actor_user_id"],
        )
    session.expire_all()
    case = session.get(VisaCase, case_id)
    assert case is not None
    assert case.status == "not_started"
    assert session.query(VisaCaseHistory).filter_by(
        visa_case_id=case_id, action="status_changed"
    ).count() == 0


def test_visa_document_upload_download_and_remove(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    created = create_visa_case(client, session)
    monkeypatch.setattr(settings, "visa_documents_dir", tmp_path)
    case_id = created["case"]["id"]
    uploaded = client.post(
        f"/visa-cases/{case_id}/documents",
        headers=headers(),
        data={"document_type": "passport"},
        files={"upload": ("passport.pdf", b"%PDF-1.7\nprivate-document", "application/pdf")},
    )
    assert uploaded.status_code == 201
    metadata = uploaded.json()
    assert metadata["original_filename"] == "passport.pdf"
    assert metadata["mime_type"] == "application/pdf"
    assert "storage_key" not in metadata
    assert "path" not in metadata

    listed = client.get(
        f"/visa-cases/{case_id}/documents", headers=headers()
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [metadata["id"]]
    downloaded = client.get(
        f"/visa-cases/{case_id}/documents/{metadata['id']}",
        headers=headers(),
    )
    assert downloaded.status_code == 200
    assert downloaded.content == b"%PDF-1.7\nprivate-document"
    assert downloaded.headers["x-content-type-options"] == "nosniff"
    assert "private, no-store" in downloaded.headers["cache-control"]

    other = create_visa_case(client, session, passport="TRV-3")
    cross_case = client.get(
        f"/visa-cases/{other['case']['id']}/documents/{metadata['id']}",
        headers=headers(),
    )
    assert cross_case.status_code == 404
    removed = client.delete(
        f"/visa-cases/{case_id}/documents/{metadata['id']}",
        headers=headers(),
    )
    assert removed.status_code == 204
    assert not list(tmp_path.glob("*.pdf"))
    assert client.get(
        f"/visa-cases/{case_id}/documents/{metadata['id']}",
        headers=headers(),
    ).status_code == 404
    assert client.delete(
        f"/visa-cases/{case_id}/documents/{metadata['id']}",
        headers=headers(),
    ).status_code == 404
    assert client.get(
        f"/visa-cases/{case_id}/documents/{metadata['id']}"
    ).status_code == 401


@pytest.mark.parametrize(
    ("filename", "mime_type", "content"),
    [
        ("fake.exe", "application/octet-stream", b"MZfake"),
        ("image.pdf", "image/png", b"%PDF-1.7"),
        ("fake.png", "image/png", b"not png bytes"),
        ("../secret.pdf", "application/pdf", b"%PDF-1.7"),
    ],
)
def test_visa_document_upload_rejects_unsafe_format_or_filename(
    client: TestClient,
    session: Session,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    filename: str,
    mime_type: str,
    content: bytes,
) -> None:
    created = create_visa_case(client, session)
    monkeypatch.setattr(settings, "visa_documents_dir", tmp_path)
    response = client.post(
        f"/visa-cases/{created['case']['id']}/documents",
        headers=headers(),
        data={"document_type": "other"},
        files={"upload": (filename, content, mime_type)},
    )
    assert response.status_code == 422
    assert not list(tmp_path.glob("*")) if tmp_path.exists() else True


def test_visa_document_upload_limits_size_and_rolls_back_file_write(
    client: TestClient,
    session: Session,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = create_visa_case(client, session)
    monkeypatch.setattr(settings, "visa_documents_dir", tmp_path)
    too_large = client.post(
        f"/visa-cases/{created['case']['id']}/documents",
        headers=headers(),
        data={"document_type": "other"},
        files={
            "upload": (
                "large.pdf",
                b"%PDF-" + b"x" * (10 * 1024 * 1024),
                "application/pdf",
            )
        },
    )
    assert too_large.status_code == 422
    assert not list(tmp_path.glob("*")) if tmp_path.exists() else True

    service = VisaService(session, LocalVisaDocumentStorage(tmp_path))

    def fail_record(*args: object, **kwargs: object) -> None:
        raise RuntimeError("history persistence failed")

    monkeypatch.setattr(service, "_record", fail_record)
    with pytest.raises(RuntimeError, match="history persistence failed"):
        service._add_document_sync(
            created["case"]["id"],
            VisaDocumentType.OTHER,
            "valid.pdf",
            "application/pdf",
            b"%PDF-1.7\ncontent",
            session.info["actor_user_id"],
        )
    assert not list(tmp_path.glob("*"))
    assert session.query(VisaDocument).filter_by(
        visa_case_id=created["case"]["id"]
    ).count() == 0


def test_missing_visa_file_is_reported_and_stale_metadata_can_be_removed(
    client: TestClient,
    session: Session,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = create_visa_case(client, session)
    monkeypatch.setattr(settings, "visa_documents_dir", tmp_path)
    uploaded = client.post(
        f"/visa-cases/{created['case']['id']}/documents",
        headers=headers(),
        data={"document_type": "photo"},
        files={"upload": ("photo.jpg", b"\xff\xd8\xffphoto", "image/jpeg")},
    )
    assert uploaded.status_code == 201
    document = session.get(VisaDocument, uploaded.json()["id"])
    assert document is not None
    (tmp_path / document.storage_key).unlink()
    assert client.get(
        f"/visa-cases/{created['case']['id']}/documents/{document.id}",
        headers=headers(),
    ).status_code == 404
    assert client.delete(
        f"/visa-cases/{created['case']['id']}/documents/{document.id}",
        headers=headers(),
    ).status_code == 204
    assert session.get(VisaDocument, document.id) is None


def test_visa_requirement_controls_payment_and_resume(
    client: TestClient, session: Session
) -> None:
    created = create_visa_case(client, session)
    booking_id = created["booking"]["id"]
    case_id = created["case"]["id"]
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.current_step = "review"
    session.commit()

    undecided = client.put(
        f"/bookings/{booking_id}",
        headers=headers(),
        json={"current_step": "payment"},
    )
    assert undecided.status_code == 200

    booking.status = "draft"
    booking.current_step = "travelers"
    session.commit()
    assert client.post(
        f"/bookings/{booking_id}/suspend",
        headers=headers(),
        json={"reason": "Waiting for visa determination"},
    ).status_code == 200
    assert client.post(
        f"/bookings/{booking_id}/resume", headers=headers(), json={}
    ).status_code == 409

    client.patch(
        f"/visa-cases/{case_id}",
        headers=headers(),
        json={"visa_required": False},
    )
    resumed = client.post(
        f"/bookings/{booking_id}/resume", headers=headers(), json={}
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "draft"

    required_case = create_visa_case(client, session, passport="TRV-3")
    required_case_id = required_case["case"]["id"]
    client.patch(
        f"/visa-cases/{required_case_id}",
        headers=headers(),
        json={"visa_required": True},
    )
    booking = session.get(Booking, required_case["booking"]["id"])
    assert booking is not None
    booking.current_step = "review"
    session.commit()
    blocked_payment = client.put(
        f"/bookings/{booking.id}",
        headers=headers(),
        json={"current_step": "payment"},
    )
    assert blocked_payment.status_code == 409

    suspended = client.post(
        f"/bookings/{booking.id}/suspend",
        headers=headers(),
        json={"reason": "Awaiting visa review"},
    )
    assert suspended.status_code == 200
    blocked_resume = client.post(
        f"/bookings/{booking.id}/resume", headers=headers(), json={}
    )
    assert blocked_resume.status_code == 409
    for visa_status in (
        "documents_required",
        "documents_review",
        "ready_to_submit",
        "submitted",
        "under_review",
        "approved",
    ):
        response = client.post(
            f"/visa-cases/{required_case_id}/status",
            headers=headers(),
            json={"status": visa_status},
        )
        assert response.status_code == 200
    resumed_required = client.post(
        f"/bookings/{booking.id}/resume", headers=headers(), json={}
    )
    assert resumed_required.status_code == 200
    assert resumed_required.json()["status"] == "draft"


def payment_ready_booking(
    client: TestClient, session: Session, *, traveler_ids: list[int] | None = None
) -> int:
    response = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, traveler_ids or [traveler_id(session)]),
    )
    assert response.status_code == 201
    booking_id = response.json()["id"]
    booking = session.get(Booking, booking_id)
    assert booking is not None
    tour = session.get(Tour, booking.tour_id)
    assert tour is not None
    booking.current_step = "payment"
    booking.departure_date = tour.start_date
    booking.return_date = tour.end_date
    session.commit()
    return booking_id


def test_test_payment_success_and_event_replay(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)
    created = client.post(
        f"/bookings/{booking_id}/payments",
        headers=headers(),
        json={"idempotency_key": "attempt-1"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["payment"]["amount"] == "125.50"
    assert body["payment"]["currency"] == "RUB"
    assert body["payment"]["is_test"] is True
    assert body["booking_status"] == "awaiting_payment"
    payment_history = (
        session.query(BookingStatusHistory)
        .filter_by(booking_id=booking_id, new_status="awaiting_payment")
        .one()
    )
    assert payment_history.actor_user_id == session.info["actor_user_id"]

    result_data = {"event_id": "test-event-success", "outcome": "succeeded"}
    result = client.post(
        f"/payments/{body['payment']['id']}/test-result",
        headers=headers(),
        json=result_data,
    )
    assert result.status_code == 200
    assert result.json()["payment"]["status"] == "succeeded"
    assert result.json()["booking_status"] == "confirmed"
    assert session.get(Booking, booking_id).status == "confirmed"

    replay = client.post(
        f"/payments/{body['payment']['id']}/test-result",
        headers=headers(),
        json=result_data,
    )
    assert replay.status_code == 200
    assert replay.json()["duplicate"] is True
    assert session.query(PaymentWebhookEvent).count() == 1
    assert len(
        client.get(
            f"/bookings/{booking_id}/payments", headers=headers()
        ).json()
    ) == 1


def test_payment_attempt_reuses_idempotency_and_uses_hotel_total(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)
    booking = session.get(Booking, booking_id)
    assert booking is not None
    hotel = create_hotel(session, price_per_night="80.00")
    check_in = booking.departure_date
    check_out = check_in + timedelta(days=2)
    added = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
            "rooms": 1,
        },
    )
    assert added.status_code == 200
    total_price = added.json()["total_price"]
    assert total_price == "285.50"

    request = {"idempotency_key": "hotel-attempt"}
    first = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json=request
    )
    replay = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json=request
    )
    assert first.status_code == replay.status_code == 201
    assert replay.json()["duplicate"] is True
    assert replay.json()["payment"]["id"] == first.json()["payment"]["id"]
    assert first.json()["payment"]["amount"] == total_price
    assert len(
        [item for item in session.get(Booking, booking_id).items if item.item_type == "hotel"]
    ) == 1


def test_payment_rejects_missing_booking_and_mixed_currency(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    missing = client.post(
        "/bookings/99999/payments", headers=headers(), json={}
    )
    assert missing.status_code == 404

    mixed_booking_id = payment_ready_booking(client, session)
    mixed_booking = session.get(Booking, mixed_booking_id)
    assert mixed_booking is not None
    mixed_booking.items[0].currency = "USD"
    session.commit()
    mixed = client.post(
        f"/bookings/{mixed_booking_id}/payments", headers=headers(), json={}
    )
    assert mixed.status_code == 409
    assert "incompatible currencies" in mixed.json()["detail"]


def test_manual_flight_can_be_added_and_paid_idempotently(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = create_usd_flight_booking(client, session)
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.departure_date = date.today() + timedelta(days=30)
    booking.return_date = date.today() + timedelta(days=37)
    session.commit()
    hotel = create_hotel(session, price_per_night="80.00")
    hotel_response = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": booking.departure_date.isoformat(),
            "check_out": (booking.departure_date + timedelta(days=2)).isoformat(),
            "rooms": 1,
        },
    )
    assert hotel_response.status_code == 200
    assert hotel_response.json()["total_price"] == "285.50"

    added = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(
            session, booking_id, price="320.00"
        ),
    )
    assert added.status_code == 200
    body = added.json()
    assert body["total_price"] == "605.50"
    flight_item = next(item for item in body["items"] if item["item_type"] == "flight")
    assert flight_item["line_total"] == "320.00"
    assert flight_item["flight_snapshot"]["provider"] == "manual"

    booking = session.get(Booking, booking_id)
    assert booking is not None
    for step in ("travelers", "hotels", "flights", "visa", "review", "payment"):
        moved = client.put(
            f"/bookings/{booking_id}",
            headers=headers(),
            json={"current_step": step},
        )
        assert moved.status_code == 200

    first = client.post(
        f"/bookings/{booking_id}/payments",
        headers=headers(),
        json={"idempotency_key": "flight-test-attempt"},
    )
    replay = client.post(
        f"/bookings/{booking_id}/payments",
        headers=headers(),
        json={"idempotency_key": "flight-test-attempt"},
    )
    assert first.status_code == replay.status_code == 201
    assert first.json()["payment"]["amount"] == "605.50"
    assert replay.json()["duplicate"] is True
    assert replay.json()["payment"]["id"] == first.json()["payment"]["id"]

    result = client.post(
        f"/payments/{first.json()['payment']['id']}/test-result",
        headers=headers(),
        json={"event_id": "flight-test-success", "outcome": "succeeded"},
    )
    assert result.status_code == 200
    assert result.json()["payment"]["status"] == "succeeded"
    assert result.json()["booking_status"] == "confirmed"


def test_manual_flight_item_price_mismatch_cannot_be_paid(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = create_usd_flight_booking(client, session)
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.departure_date = date.today() + timedelta(days=30)
    booking.return_date = date.today() + timedelta(days=37)
    session.commit()
    added = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(
            session, booking_id, price="320.00"
        ),
    )
    assert added.status_code == 200
    booking = session.get(Booking, booking_id)
    assert booking is not None
    flight = next(item for item in booking.items if item.item_type == "flight")
    flight.line_total = Decimal("1.00")
    session.commit()

    booking.current_step = "payment"
    session.commit()
    response = client.post(
        f"/bookings/{booking_id}/payments",
        headers=headers(),
        json={},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["requires_explicit_confirmation"] is True


def test_manual_flight_payment_uses_existing_test_mode(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allowed_booking_id = payment_ready_booking(client, session)
    monkeypatch.setattr(settings, "payments_test_mode", False)
    allowed_flight = client.post(
        f"/bookings/{allowed_booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, allowed_booking_id, price="25.00"),
    )
    assert allowed_flight.status_code == 200
    blocked_payment = client.post(
        f"/bookings/{allowed_booking_id}/payments",
        headers=headers(),
        json={},
    )
    assert blocked_payment.status_code == 409

    monkeypatch.setattr(settings, "payments_test_mode", True)
    payment = client.post(
        f"/bookings/{allowed_booking_id}/payments",
        headers=headers(),
        json={"idempotency_key": "manual-flight-payment"},
    )
    assert payment.status_code == 201
    assert payment.json()["payment"]["amount"] == "150.50"


def test_payment_creation_rolls_back_when_history_write_fails(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)

    def fail_history(*args, **kwargs) -> None:
        raise InvalidStateError("history write failed")

    monkeypatch.setattr(
        "app.services.payment_service.PaymentService._record_booking_status",
        fail_history,
    )
    response = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json={}
    )
    assert response.status_code == 409
    assert session.query(Payment).count() == 0
    assert session.get(Booking, booking_id).status == "draft"


def test_test_payment_failure_and_expired_attempt(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)
    created = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json={}
    )
    payment_id = created.json()["payment"]["id"]
    failed = client.post(
        f"/payments/{payment_id}/test-result",
        headers=headers(),
        json={
            "event_id": "test-event-failure",
            "outcome": "failed",
            "reason": "declined",
        },
    )
    assert failed.status_code == 200
    assert failed.json()["payment"]["status"] == "failed"
    assert failed.json()["booking_status"] == "draft"

    second_booking_id = payment_ready_booking(client, session)
    second_created = client.post(
        f"/bookings/{second_booking_id}/payments", headers=headers(), json={}
    )
    second_payment_id = second_created.json()["payment"]["id"]
    payment = session.get(Payment, second_payment_id)
    assert payment is not None
    payment.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
        seconds=1
    )
    session.commit()
    expiry = client.post(
        f"/payments/{second_payment_id}/expire", headers=headers()
    )
    assert expiry.status_code == 200
    assert expiry.json()["payment"]["status"] == "expired"
    expiry_replay = client.post(
        f"/payments/{second_payment_id}/expire", headers=headers()
    )
    assert expiry_replay.status_code == 200
    assert expiry_replay.json()["duplicate"] is True
    expired = client.post(
        f"/payments/{second_payment_id}/test-result",
        headers=headers(),
        json={"event_id": "test-event-expired", "outcome": "failed"},
    )
    assert expired.status_code == 200
    assert expired.json()["payment"]["status"] == "expired"
    assert expired.json()["booking_status"] == "expired"
    late_success = client.post(
        f"/payments/{second_payment_id}/test-result",
        headers=headers(),
        json={"event_id": "test-event-late-success", "outcome": "succeeded"},
    )
    assert late_success.status_code == 200
    assert late_success.json()["payment"]["status"] == "succeeded"
    assert late_success.json()["payment"]["requires_manual_review"] is True
    assert late_success.json()["booking_status"] == "expired"


def test_test_payment_price_change_requires_manual_review(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)
    created = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json={}
    )
    payment_id = created.json()["payment"]["id"]
    tour = session.query(Tour).one()
    tour.base_price = Decimal("150.00")
    session.commit()

    result = client.post(
        f"/payments/{payment_id}/test-result",
        headers=headers(),
        json={"event_id": "test-event-price-change", "outcome": "succeeded"},
    )
    assert result.status_code == 200
    assert result.json()["payment"]["status"] == "succeeded"
    assert result.json()["payment"]["requires_manual_review"] is True
    assert result.json()["booking_status"] == "awaiting_payment"
    assert session.get(Booking, booking_id).status == "awaiting_payment"


def test_payment_api_auth_and_test_mode_gate(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    booking_id = payment_ready_booking(client, session)
    unauthorized = client.post(
        f"/bookings/{booking_id}/payments",
        headers=headers("viewer"),
        json={},
    )
    assert unauthorized.status_code == 403

    monkeypatch.setattr(settings, "payments_test_mode", False)
    disabled_create = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json={}
    )
    assert disabled_create.status_code == 409
    monkeypatch.setattr(settings, "payments_test_mode", True)
    created = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json={}
    )
    assert created.status_code == 201
    monkeypatch.setattr(settings, "payments_test_mode", False)
    disabled = client.post(
        f"/payments/{created.json()['payment']['id']}/test-result",
        headers=headers(),
        json={"event_id": "disabled-event", "outcome": "succeeded"},
    )
    assert disabled.status_code == 409


def test_payment_routes_are_registered_in_openapi(client: TestClient) -> None:
    paths = client.app.openapi()["paths"]
    assert "/bookings/{booking_id}/payments" in paths
    assert "/payments/{payment_id}" in paths
    assert "/payments/{payment_id}/test-result" in paths
    assert "/payments/{payment_id}/expire" in paths


def create_succeeded_payment(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, int]:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)
    created = client.post(
        f"/bookings/{booking_id}/payments",
        headers=headers(),
        json={"idempotency_key": f"cancel-payment-{booking_id}"},
    )
    assert created.status_code == 201
    payment_id = created.json()["payment"]["id"]
    succeeded = client.post(
        f"/payments/{payment_id}/test-result",
        headers=headers(),
        json={
            "event_id": f"cancel-success-{booking_id}",
            "outcome": "succeeded",
        },
    )
    assert succeeded.status_code == 200
    return booking_id, payment_id


def test_cancel_pending_payment_conflicts_and_completed_booking_is_rejected(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "payments_test_mode", True)
    booking_id = payment_ready_booking(client, session)
    created = client.post(
        f"/bookings/{booking_id}/payments", headers=headers(), json={}
    )
    assert created.status_code == 201
    pending_cancel = client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    )
    assert pending_cancel.status_code == 409
    assert session.get(Booking, booking_id).status == "awaiting_payment"

    completed_booking = client.post(
        "/bookings",
        headers=headers(),
        json=payload(session, [traveler_id(session)]),
    ).json()
    completed = session.get(Booking, completed_booking["id"])
    completed.status = "completed"
    session.commit()
    denied = client.post(
        f"/bookings/{completed.id}/cancel", headers=headers(), json={}
    )
    assert denied.status_code == 409

    expired_booking = client.post(
        "/bookings", headers=headers(), json=payload(session)
    ).json()
    expired = session.get(Booking, expired_booking["id"])
    expired.status = "expired"
    session.commit()
    assert client.post(
        f"/bookings/{expired.id}/cancel", headers=headers(), json={}
    ).status_code == 409

    manual_booking_id, manual_payment_id = create_succeeded_payment(
        client, session, monkeypatch
    )
    manual_payment = session.get(Payment, manual_payment_id)
    manual_payment.requires_manual_review = True
    session.commit()
    manual_review_cancel = client.post(
        f"/bookings/{manual_booking_id}/cancel", headers=headers(), json={}
    )
    assert manual_review_cancel.status_code == 409
    assert session.get(Booking, manual_booking_id).status == "confirmed"


def test_cancellation_with_payment_requires_review_and_refund_is_internal(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id, payment_id = create_succeeded_payment(client, session, monkeypatch)
    cancelled = client.post(
        f"/bookings/{booking_id}/cancel",
        headers=headers(),
        json={"reason": "Guest cancellation"},
    )
    assert cancelled.status_code == 200
    details = client.get(
        f"/bookings/{booking_id}/cancellation", headers=headers()
    )
    assert details.status_code == 200
    assert details.json()["refund_requires_manual_review"] is True
    cancellation_id = details.json()["id"]
    assert any(
        f"Cancellation {cancellation_id}" in (entry.reason or "")
        for entry in session.query(BookingStatusHistory)
        .filter_by(booking_id=booking_id)
        .all()
    )

    request = {
        "idempotency_key": "refund-1",
        "reason": "Manual refund review required",
    }
    created = client.post(
        f"/payments/{payment_id}/refunds", headers=headers(), json=request
    )
    assert created.status_code == 201
    refund = created.json()["refund"]
    assert refund["amount"] == "125.50"
    assert refund["currency"] == "RUB"
    assert refund["status"] == "pending"
    assert refund["requires_manual_review"] is True
    assert refund["is_internal_record"] is True
    assert created.json()["actual_transfer_performed"] is False
    assert refund["cancellation_id"] == cancellation_id

    replay = client.post(
        f"/payments/{payment_id}/refunds", headers=headers(), json=request
    )
    assert replay.status_code == 201
    assert replay.json()["duplicate"] is True
    assert replay.json()["refund"]["id"] == refund["id"]
    assert len(
        client.get(
            f"/payments/{payment_id}/refunds", headers=headers()
        ).json()
    ) == 1

    missing_manager_amount = client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers(),
        json={"decision": "approve", "reason": "Missing decision amount"},
    )
    assert missing_manager_amount.status_code == 409
    excessive_manager_amount = client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers(),
        json={
            "decision": "approve",
            "reason": "Excessive decision amount",
            "approved_amount": "125.51",
        },
    )
    assert excessive_manager_amount.status_code == 409
    approved = client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers(),
        json={
            "decision": "approve",
            "reason": "Approved as internal accounting",
            "approved_amount": "100.00",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["refund"]["status"] == "approved"
    assert approved.json()["refund"]["amount"] == "100.00"
    recorded = client.post(
        f"/refunds/{refund['id']}/record", headers=headers()
    )
    assert recorded.status_code == 200
    assert recorded.json()["refund"]["status"] == "recorded"
    assert recorded.json()["actual_transfer_performed"] is False
    repeated_record = client.post(
        f"/refunds/{refund['id']}/record", headers=headers()
    )
    assert repeated_record.status_code == 200
    assert repeated_record.json()["duplicate"] is True
    assert session.get(Payment, payment_id).status == "succeeded"
    refund_events = (
        session.query(PaymentWebhookEvent)
        .filter_by(payment_id=payment_id, source="internal-refund")
        .order_by(PaymentWebhookEvent.id)
        .all()
    )
    assert [event.event_type for event in refund_events] == [
        "refund_created",
        "refund_approved",
        "refund_recorded",
    ]


def test_cancelled_booking_rejects_overpayment_and_duplicate_refunds(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id, payment_id = create_succeeded_payment(client, session, monkeypatch)
    assert client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    ).status_code == 200
    payment = session.get(Payment, payment_id)
    payment.amount = Decimal("0.01")
    session.commit()
    oversized = client.post(
        f"/payments/{payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "overpayment", "amount": "500.00"},
    )
    assert oversized.status_code == 422
    accepted = client.post(
        f"/payments/{payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "refund-small"},
    )
    assert accepted.status_code == 201
    assert accepted.json()["refund"]["amount"] == "0.01"
    duplicate_different_key = client.post(
        f"/payments/{payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "refund-second"},
    )
    assert duplicate_different_key.status_code == 409


def test_cancellation_rule_retention_and_currency_validation(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id, payment_id = create_succeeded_payment(client, session, monkeypatch)
    booking = session.get(Booking, booking_id)
    session.add(
        CancellationRule(
            tour_id=booking.tour_id,
            retention_percent=Decimal("25.00"),
        )
    )
    session.commit()
    cancelled = client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    )
    assert cancelled.status_code == 200
    cancellation = client.get(
        f"/bookings/{booking_id}/cancellation", headers=headers()
    )
    assert cancellation.json()["refund_requires_manual_review"] is False
    refund = client.post(
        f"/payments/{payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "rule-refund"},
    )
    assert refund.status_code == 201
    assert refund.json()["refund"]["amount"] == "94.12"
    assert refund.json()["refund"]["requires_manual_review"] is False

    second_booking_id, second_payment_id = create_succeeded_payment(
        client, session, monkeypatch
    )
    second_booking = session.get(Booking, second_booking_id)
    session.add(
        CancellationRule(
            booking_id=second_booking.id,
            fixed_retention_amount=Decimal("5.00"),
            fixed_currency="USD",
        )
    )
    session.commit()
    mismatch_cancel = client.post(
        f"/bookings/{second_booking_id}/cancel",
        headers=headers(),
        json={},
    )
    assert mismatch_cancel.status_code == 409
    assert session.get(Booking, second_booking_id).status == "confirmed"
    incompatible = client.post(
        f"/payments/{second_payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "currency-refund"},
    )
    assert incompatible.status_code == 409
    assert "cancelled" in incompatible.json()["detail"]

    blocked_booking_id, _ = create_succeeded_payment(
        client, session, monkeypatch
    )
    blocked_booking = session.get(Booking, blocked_booking_id)
    session.add(
        CancellationRule(
            booking_id=blocked_booking.id,
            is_cancellation_allowed=False,
        )
    )
    session.commit()
    blocked = client.post(
        f"/bookings/{blocked_booking_id}/cancel",
        headers=headers(),
        json={},
    )
    assert blocked.status_code == 409
    assert session.get(Booking, blocked_booking_id).status == "confirmed"


def test_cancellation_and_refund_access_history_and_atomicity(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id, payment_id = create_succeeded_payment(client, session, monkeypatch)
    denied = client.post(
        f"/bookings/{booking_id}/cancel",
        headers=headers("viewer"),
        json={},
    )
    assert denied.status_code == 403

    def fail_status_history(*args, **kwargs) -> None:
        raise InvalidStateError("history unavailable")

    monkeypatch.setattr(
        "app.services.booking_service.BookingService._record_status",
        fail_status_history,
    )
    failed_cancel = client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    )
    assert failed_cancel.status_code == 409
    assert session.get(Booking, booking_id).status == "confirmed"
    assert session.query(BookingCancellation).filter_by(
        booking_id=booking_id
    ).count() == 0
    monkeypatch.undo()

    assert client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    ).status_code == 200
    refund = client.post(
        f"/payments/{payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "audit-refund"},
    ).json()["refund"]
    assert client.get(
        f"/refunds/{refund['id']}", headers=headers("viewer")
    ).status_code == 403
    assert client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers("viewer"),
        json={"decision": "reject", "reason": "Unauthorized"},
    ).status_code == 403
    rejected = client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers(),
        json={"decision": "reject", "reason": "Manager rejected"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["refund"]["status"] == "rejected"
    repeated_rejection = client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers(),
        json={"decision": "reject", "reason": "Repeat decision"},
    )
    assert repeated_rejection.status_code == 200
    assert repeated_rejection.json()["duplicate"] is True
    changed_decision = client.post(
        f"/refunds/{refund['id']}/decision",
        headers=headers(),
        json={"decision": "approve", "reason": "Cannot reverse rejection"},
    )
    assert changed_decision.status_code == 409


def test_cancellation_and_refund_routes_are_in_openapi(client: TestClient) -> None:
    paths = client.app.openapi()["paths"]
    assert "/bookings/{booking_id}/cancellation" in paths
    assert "/payments/{payment_id}/refunds" in paths
    assert "/refunds/{refund_id}" in paths
    assert "/refunds/{refund_id}/decision" in paths
    assert "/refunds/{refund_id}/record" in paths


def test_refund_and_audit_event_roll_back_together(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking_id, payment_id = create_succeeded_payment(client, session, monkeypatch)
    assert client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    ).status_code == 200

    def fail_audit(*args, **kwargs) -> None:
        raise InvalidStateError("audit insert failed")

    monkeypatch.setattr(
        "app.services.payment_service.PaymentService._record_refund_event",
        fail_audit,
    )
    failed = client.post(
        f"/payments/{payment_id}/refunds",
        headers=headers(),
        json={"idempotency_key": "rollback-refund"},
    )
    assert failed.status_code == 409
    assert session.query(PaymentRefund).count() == 0
    assert (
        session.query(PaymentWebhookEvent)
        .filter_by(source="internal-refund")
        .count()
        == 0
    )


def create_document_booking(
    client: TestClient,
    session: Session,
    guest_passport: str,
    *,
    confirmed: bool,
) -> tuple[int, int]:
    tour = session.query(Tour).one()
    guest = session.query(Client).filter_by(passport=guest_passport).one()
    response = client.post(
        "/bookings",
        headers=headers(),
        json={
            **payload(session, [guest.id]),
            "departure_date": tour.start_date.isoformat(),
            "return_date": tour.end_date.isoformat(),
        },
    )
    assert response.status_code == 201
    booking = session.get(Booking, response.json()["id"])
    assert booking is not None
    traveler = next(
        entry for entry in booking.travelers if entry.client_id == guest.id
    )
    if confirmed:
        booking.status = "confirmed"
        session.commit()
    return booking.id, traveler.id


def add_successful_booking_payment(
    session: Session, booking_id: int
) -> None:
    booking = session.get(Booking, booking_id)
    assert booking is not None
    session.add(
        Payment(
            booking_id=booking_id,
            public_id=f"complete-test-{booking_id}",
            amount=booking.total_price,
            currency=booking.currency,
            status="succeeded",
            is_test=True,
            requires_manual_review=False,
            expires_at=(
                datetime.now(timezone.utc).replace(tzinfo=None)
                + timedelta(days=1)
            ),
        )
    )
    session.commit()


def test_complete_booking_records_history_is_idempotent_and_role_protected(
    client: TestClient, session: Session
) -> None:
    booking_id, _ = create_document_booking(
        client, session, "TRV-2", confirmed=True
    )
    add_successful_booking_payment(session, booking_id)

    assert client.post(
        f"/bookings/{booking_id}/complete", headers=headers("viewer")
    ).status_code == 403

    response = client.post(
        f"/bookings/{booking_id}/complete", headers=headers()
    )
    assert response.status_code == 200
    assert response.json()["status"] == "completed"

    repeated = client.post(
        f"/bookings/{booking_id}/complete", headers=headers()
    )
    assert repeated.status_code == 409
    assert "already completed" in repeated.json()["detail"]

    history = (
        session.query(BookingStatusHistory)
        .filter_by(booking_id=booking_id, new_status="completed")
        .all()
    )
    assert len(history) == 1
    assert history[0].old_status == "confirmed"
    assert history[0].actor_user_id == session.info["actor_user_id"]


@pytest.mark.parametrize("terminal_status", ["cancelled", "expired"])
def test_complete_booking_rejects_terminal_statuses(
    client: TestClient,
    session: Session,
    terminal_status: str,
) -> None:
    booking_id, _ = create_document_booking(
        client, session, "TRV-2", confirmed=False
    )
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.status = terminal_status
    session.commit()

    response = client.post(
        f"/bookings/{booking_id}/complete", headers=headers()
    )
    assert response.status_code == 409
    assert terminal_status in response.json()["detail"]
    assert (
        session.query(BookingStatusHistory)
        .filter_by(booking_id=booking_id, new_status="completed")
        .count()
        == 0
    )


def test_complete_booking_requires_full_payment(
    client: TestClient, session: Session
) -> None:
    booking_id, _ = create_document_booking(
        client, session, "TRV-2", confirmed=True
    )

    response = client.post(
        f"/bookings/{booking_id}/complete", headers=headers()
    )
    assert response.status_code == 409
    assert "successful payment" in response.json()["detail"]
    assert session.get(Booking, booking_id).status == "confirmed"


def add_document_hotel(
    client: TestClient,
    session: Session,
    booking_id: int,
    name: str,
) -> int:
    country = session.query(Country).one()
    tour = session.query(Tour).one()
    hotel = Hotel(
        country_id=country.id,
        city="Монреаль",
        name=name,
        stars=4,
        price_per_night=Decimal("125.00"),
    )
    session.add(hotel)
    session.commit()
    check_in = tour.start_date + timedelta(days=1)
    check_out = check_in + timedelta(days=2)
    response = client.post(
        f"/bookings/{booking_id}/hotels",
        headers=headers(),
        json={
            "hotel_id": hotel.id,
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
            "rooms": 1,
        },
    )
    assert response.status_code == 200
    return next(
        item["id"]
        for item in response.json()["items"]
        if item["item_type"] == "hotel"
    )


def test_hotel_voucher_pdf_and_access_rules(
    client: TestClient, session: Session
) -> None:
    guest = session.query(Client).filter_by(passport="TRV-2").one()
    guest.name = "Андрей"
    guest.surname = "Фёдоров"
    session.commit()

    booking_id, _ = create_document_booking(
        client, session, "TRV-2", confirmed=False
    )
    hotel_item_id = add_document_hotel(
        client, session, booking_id, "Отель Северный"
    )
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.status = "confirmed"
    session.commit()

    response = client.get(
        f"/bookings/{booking_id}/documents/hotel-vouchers/{hotel_item_id}",
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="voucher_booking{booking_id}_hotel{hotel_item_id}.pdf"'
    )
    assert response.content.startswith(b"%PDF")

    assert client.get(
        f"/bookings/{booking_id}/documents/hotel-vouchers/{hotel_item_id}",
        headers=headers("viewer"),
    ).status_code == 403
    assert client.get(
        f"/bookings/{booking_id}/documents/hotel-vouchers/999999",
        headers=headers(),
    ).status_code == 404

    other_booking_id, other_traveler_id = create_document_booking(
        client, session, "TRV-3", confirmed=False
    )
    other_hotel_id = add_document_hotel(
        client, session, other_booking_id, "Отель Южный"
    )
    assert client.get(
        f"/bookings/{booking_id}/documents/hotel-vouchers/{other_hotel_id}",
        headers=headers(),
    ).status_code == 404
    assert client.get(
        f"/bookings/{other_booking_id}/documents/tickets/{other_traveler_id}",
        headers=headers(),
    ).status_code == 409


def test_traveler_ticket_pdf_has_one_page_per_flight(
    client: TestClient, session: Session
) -> None:
    guest = session.query(Client).filter_by(passport="TRV-2").one()
    guest.name = "Андрей"
    guest.surname = "Фёдоров"
    session.commit()
    booking_id, traveler_id_value = create_document_booking(
        client, session, "TRV-2", confirmed=False
    )
    other_booking_id, other_traveler_id = create_document_booking(
        client, session, "TRV-3", confirmed=True
    )
    for _ in range(2):
        response = client.post(
            f"/bookings/{booking_id}/flights/manual",
            headers=headers(),
            json=manual_flight_payload(session, booking_id),
        )
        assert response.status_code == 200

    booking = session.get(Booking, booking_id)
    assert booking is not None
    flight_item_id = next(item.id for item in booking.items if item.item_type == "flight")
    booking.status = "confirmed"
    session.commit()

    response = client.get(
        f"/bookings/{booking_id}/documents/tickets/{traveler_id_value}",
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="tickets_booking{booking_id}_traveler{traveler_id_value}.pdf"'
    )
    assert response.content.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page\b", response.content)) == 2

    assert client.get(
        f"/bookings/{booking_id}/documents/tickets/{other_traveler_id}",
        headers=headers(),
    ).status_code == 404
    assert client.get(
        f"/bookings/{other_booking_id}/documents/tickets/{other_traveler_id}",
        headers=headers(),
    ).json()["detail"] == "У путешественника нет перелётов"
    assert client.get(
        f"/bookings/{booking_id}/documents/hotel-vouchers/{flight_item_id}",
        headers=headers(),
    ).status_code == 404

    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.status = "completed"
    session.commit()
    assert client.get(
        f"/bookings/{booking_id}/documents/tickets/{traveler_id_value}",
        headers=headers(),
    ).status_code == 200


def test_booking_documents_render_booking_number_and_traveler_name(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guest = session.query(Client).filter_by(passport="TRV-2").one()
    guest.name = "Андрей"
    guest.surname = "Фёдоров"
    session.commit()
    booking_id, traveler_id_value = create_document_booking(
        client, session, "TRV-2", confirmed=False
    )
    hotel_item_id = add_document_hotel(
        client, session, booking_id, "Отель Северный"
    )
    flight_response = client.post(
        f"/bookings/{booking_id}/flights/manual",
        headers=headers(),
        json=manual_flight_payload(session, booking_id),
    )
    assert flight_response.status_code == 200
    booking = session.get(Booking, booking_id)
    assert booking is not None
    booking.status = "confirmed"
    session.commit()

    rendered_text: list[str] = []
    original_build_pdf = DocumentService._build_pdf

    def collect_text(value: object) -> None:
        if isinstance(value, Paragraph):
            rendered_text.append(value.getPlainText())
        elif isinstance(value, Table):
            for row in value._cellvalues:
                for cell in row:
                    collect_text(cell)
        elif isinstance(value, (list, tuple)):
            for child in value:
                collect_text(child)

    def capture_and_render(story: list[object]) -> bytes:
        for flowable in story:
            collect_text(flowable)
        return original_build_pdf(story)

    monkeypatch.setattr(
        DocumentService, "_build_pdf", staticmethod(capture_and_render)
    )
    voucher = client.get(
        f"/bookings/{booking_id}/documents/hotel-vouchers/{hotel_item_id}",
        headers=headers(),
    )
    ticket = client.get(
        f"/bookings/{booking_id}/documents/tickets/{traveler_id_value}",
        headers=headers(),
    )

    assert voucher.status_code == ticket.status_code == 200
    assert len(voucher.content) > 1000 and voucher.content.startswith(b"%PDF")
    assert len(ticket.content) > 1000 and ticket.content.startswith(b"%PDF")
    assert any(f"Бронь №{booking_id}" in text for text in rendered_text)
    assert any("Фёдоров Андрей" in text for text in rendered_text)
    assert any("FEDOROV/ANDREI" in text for text in rendered_text)
