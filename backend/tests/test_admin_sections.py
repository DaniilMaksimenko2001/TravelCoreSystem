from collections.abc import Generator
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.payments import router as payments_router
from app.api.reports import router as reports_router
from app.api.users import router as users_router
from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.core.security import verify_password
from app.db.tables import Base, register_models
from app.models.booking_model import Booking
from app.models.client_model import Client
from app.models.country_model import Country
from app.models.payment_model import BookingCancellation, Payment, PaymentRefund
from app.models.tour_model import Tour
from app.models.user_model import User, UserRole


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


@pytest.fixture
def session() -> Generator[Session, None, None]:
    register_models()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine)()
    country = Country(name="Canada", code="CAN")
    client = Client(
        name="Alex",
        surname="Ivanov",
        email="alex@example.com",
        phone="123",
        passport="P-100",
    )
    testing_session.add_all([country, client])
    testing_session.flush()
    tour = Tour(
        name="Rockies",
        country_id=country.id,
        duration_days=7,
        base_price=Decimal("100.00"),
        is_active=True,
        type="hot",
        seats_total=10,
        hot_until=date(2025, 1, 1),
        start_date=date(2025, 2, 1),
        end_date=date(2025, 2, 8),
    )
    testing_session.add(tour)
    testing_session.flush()

    booking_data = [
        ("confirmed", Decimal("300.00"), datetime(2025, 1, 10, 9, 0)),
        ("cancelled", Decimal("150.00"), datetime(2025, 2, 10, 9, 0)),
    ]
    bookings = [
        Booking(
            organizer_client_id=client.id,
            tour_id=tour.id,
            status=booking_status,
            current_step="documents",
            total_price=price,
            currency="RUB",
            created_at=created_at,
            updated_at=created_at,
            resume_count=0,
        )
        for booking_status, price, created_at in booking_data
    ]
    users = [
        User(
            username=username,
            name="Test",
            surname="User",
            email=f"{username}@example.com",
            password_hash="secret-hash",
            role=role,
            is_active=True,
            created_at=datetime(2025, 1, 1),
            updated_at=datetime(2025, 1, 1),
        )
        for username, role in (
            ("admin", UserRole.ADMIN),
            ("manager", UserRole.MANAGER),
        )
    ]
    testing_session.add_all([*bookings, *users])
    testing_session.flush()
    testing_session.add_all(
        [
            Payment(
                booking_id=bookings[0].id,
                public_id="payment-old",
                amount=Decimal("300.00"),
                currency="RUB",
                status="succeeded",
                is_test=True,
                requires_manual_review=False,
                created_at=datetime(2025, 1, 11),
                updated_at=datetime(2025, 1, 11),
                expires_at=datetime(2025, 1, 12),
                completed_at=datetime(2025, 1, 11),
            ),
            Payment(
                booking_id=bookings[1].id,
                public_id="payment-new",
                amount=Decimal("150.00"),
                currency="RUB",
                status="failed",
                is_test=True,
                requires_manual_review=False,
                created_at=datetime(2025, 2, 11),
                updated_at=datetime(2025, 2, 11),
                expires_at=datetime(2025, 2, 12),
                completed_at=datetime(2025, 2, 11),
            ),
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
    app.include_router(payments_router)
    app.include_router(reports_router)
    app.include_router(users_router)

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


def test_list_payments_returns_all_fields_in_creation_order(client: TestClient) -> None:
    response = client.get("/payments", headers=headers())

    assert response.status_code == 200
    payments = response.json()
    assert [payment["public_id"] for payment in payments] == [
        "payment-new",
        "payment-old",
    ]
    assert set(payments[0]) == {
        "id",
        "booking_id",
        "public_id",
        "amount",
        "currency",
        "status",
        "is_test",
        "requires_manual_review",
        "created_at",
        "updated_at",
        "expires_at",
        "completed_at",
    }


def test_list_users_is_admin_only_and_excludes_password_hash(client: TestClient) -> None:
    response = client.get("/users", headers=headers("admin"))

    assert response.status_code == 200
    users = response.json()
    assert {user["username"] for user in users} == {"admin", "manager"}
    assert set(users[0]) == {
        "id",
        "username",
        "name",
        "surname",
        "patronym",
        "email",
        "role",
        "is_active",
        "created_at",
        "updated_at",
    }
    assert "password_hash" not in users[0]
    assert client.get("/users", headers=headers("manager")).status_code == 403


def test_create_user_is_admin_only_and_hashes_password(
    client: TestClient, session: Session
) -> None:
    response = client.post(
        "/users",
        headers=headers("admin"),
        json={
            "username": "new.manager",
            "password": "valid-password-123",
            "name": "Алексей",
            "surname": "Смирнов",
            "patronym": "Иванович",
            "email": "new.manager@example.com",
            "role": "manager",
        },
    )

    assert response.status_code == 201
    result = response.json()
    assert result["username"] == "new.manager"
    assert result["role"] == "manager"
    assert result["is_active"] is True
    assert "password_hash" not in result
    created = session.query(User).filter_by(username="new.manager").one()
    assert created.password_hash != "valid-password-123"
    assert verify_password("valid-password-123", created.password_hash)
    assert client.post(
        "/users",
        headers=headers("manager"),
        json={
            "username": "blocked.manager",
            "password": "valid-password-123",
            "name": "Blocked",
            "surname": "Manager",
            "email": "blocked.manager@example.com",
            "role": "manager",
        },
    ).status_code == 403


def test_create_user_rejects_duplicate_username_and_email(
    client: TestClient,
) -> None:
    payload = {
        "username": "new.manager",
        "password": "valid-password-123",
        "name": "Alex",
        "surname": "Smith",
        "email": "new.manager@example.com",
        "role": "manager",
    }
    assert client.post(
        "/users", headers=headers("admin"), json=payload
    ).status_code == 201
    duplicate_username = client.post(
        "/users",
        headers=headers("admin"),
        json={**payload, "email": "other@example.com"},
    )
    assert duplicate_username.status_code == 409
    duplicate_email = client.post(
        "/users",
        headers=headers("admin"),
        json={**payload, "username": "other.manager"},
    )
    assert duplicate_email.status_code == 409


def test_create_user_validates_password_and_role(client: TestClient) -> None:
    payload = {
        "username": "new.manager",
        "password": "short",
        "name": "Alex",
        "surname": "Smith",
        "email": "new.manager@example.com",
        "role": "manager",
    }
    assert client.post(
        "/users", headers=headers("admin"), json=payload
    ).status_code == 422
    assert client.post(
        "/users",
        headers=headers("admin"),
        json={**payload, "password": "valid-password-123", "role": "viewer"},
    ).status_code == 422


def test_booking_report_applies_creation_date_range_and_returns_country_totals(
    client: TestClient,
) -> None:
    response = client.get(
        "/reports/bookings?date_from=2025-01-01&date_to=2025-01-31",
        headers=headers(),
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "country_id": 1,
            "country_name": "Canada",
            "bookings_total": 1,
            "bookings_confirmed": 1,
            "bookings_cancelled": 0,
            "revenue": "300.00",
            "currency": "RUB",
        }
    ]
    assert client.get(
        "/reports/bookings?date_from=2025-02-01&date_to=2025-01-01",
        headers=headers(),
    ).status_code == 422


def test_monthly_report_groups_statuses_and_includes_empty_months(
    client: TestClient,
) -> None:
    response = client.get(
        "/reports/bookings-by-month?date_from=2025-01-01&date_to=2025-03-31",
        headers=headers(),
    )

    assert response.status_code == 200
    months = response.json()
    assert [month["month"] for month in months] == [
        "2025-01",
        "2025-02",
        "2025-03",
    ]
    assert months[0]["total_bookings"] == 1
    assert months[0]["total_price"] == "300.00"
    assert months[0]["in_progress_count"] == 1
    assert months[0]["in_progress_percent"] == "100.00"
    assert months[1]["cancelled_count"] == 1
    assert months[1]["cancelled_total"] == "150.00"
    assert months[2]["total_bookings"] == 0
    assert months[2]["total_price"] == "0.00"


def test_revenue_report_uses_successful_payments_less_recorded_refunds(
    client: TestClient, session: Session
) -> None:
    booking = session.query(Booking).filter_by(status="cancelled").one()
    payment = session.query(Payment).filter_by(booking_id=booking.id).one()
    payment.status = "succeeded"
    cancellation = BookingCancellation(
        booking_id=booking.id,
        original_status="confirmed",
        created_at=datetime(2025, 1, 12),
    )
    session.add(cancellation)
    session.flush()
    session.add(
        PaymentRefund(
            payment_id=payment.id,
            booking_id=booking.id,
            cancellation_id=cancellation.id,
            idempotency_key="report-refund",
            amount=Decimal("50.25"),
            currency="RUB",
            status="recorded",
            created_at=datetime(2025, 1, 13),
            completed_at=datetime(2025, 1, 13),
        )
    )
    session.commit()

    response = client.get(
        "/reports/revenue-by-country?date_from=2025-02-01&date_to=2025-02-28",
        headers=headers("admin"),
    )

    assert response.status_code == 200
    report = response.json()
    assert report["total_revenue"] == "99.75"
    assert report["items"][0]["bookings_count"] == 1
    assert report["items"][0]["revenue"] == "99.75"
    assert report["items"][0]["revenue_percent"] == "100.00"


def test_booking_status_report_returns_totals_and_checks_access(
    client: TestClient,
) -> None:
    response = client.get(
        "/reports/booking-status-share?date_from=2025-01-01&date_to=2025-02-28",
        headers=headers("manager"),
    )

    assert response.status_code == 200
    report = response.json()
    assert report["total_bookings"] == 2
    assert report["total_price"] == "450.00"
    assert report["average_check"] == "225.00"
    assert report["cancelled_count"] == 1
    assert report["net_revenue"] == "300.00"
    assert sum(status["booking_count"] for status in report["statuses"]) == 2
    assert sum(
        Decimal(status["percentage"]) for status in report["statuses"]
    ) == Decimal("100.00")
    assert client.get("/reports/booking-status-share").status_code == 401
    assert client.get(
        "/reports/booking-status-share", headers=headers("viewer")
    ).status_code == 403


def test_reports_return_zero_totals_for_empty_period(client: TestClient) -> None:
    query = "date_from=2025-03-01&date_to=2025-03-31"

    monthly = client.get(f"/reports/bookings-by-month?{query}", headers=headers())
    revenue = client.get(f"/reports/revenue-by-country?{query}", headers=headers())
    statuses = client.get(
        f"/reports/booking-status-share?{query}", headers=headers()
    )

    assert monthly.status_code == revenue.status_code == statuses.status_code == 200
    assert monthly.json()[0]["total_bookings"] == 0
    assert revenue.json()["items"] == []
    assert revenue.json()["total_revenue"] == "0.00"
    assert statuses.json()["total_bookings"] == 0
    assert statuses.json()["total_price"] == "0.00"
    assert statuses.json()["average_check"] == "0.00"
    assert all(status["booking_count"] == 0 for status in statuses.json()["statuses"])
