from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.bookings import router as bookings_router
from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.db.tables import Base
from app.models.booking_model import Booking, BookingTraveler
from app.models.client_model import Client
from app.models.country_model import Country
from app.models.hotel_model import Hotel
from app.models.tour_model import Tour, TourLeg
from app.models.user_model import User, UserRole
from app.services.booking_service import BookingService
from app.repositories.tour_repository import TourRepository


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
    assert client.post(
        f"/bookings/{booking_id}/cancel", headers=headers(), json={}
    ).status_code == 409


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
