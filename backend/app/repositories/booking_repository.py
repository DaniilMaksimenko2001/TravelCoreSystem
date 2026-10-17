from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.booking_model import (
    Booking,
    BookingItem,
    BookingStatusHistory,
    BookingTraveler,
)
from app.models.tour_model import Tour
from app.repositories.base import BaseRepository


class BookingRepository(BaseRepository[Booking]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Booking)

    def get(self, booking_id: int) -> Booking | None:
        statement = (
            select(Booking)
            .options(
                selectinload(Booking.travelers),
                selectinload(Booking.items).selectinload(BookingItem.hotel),
                selectinload(Booking.tour).selectinload(Tour.legs),
            )
            .where(Booking.id == booking_id)
        )
        return self.session.scalars(statement).one_or_none()

    def get_for_update(self, booking_id: int) -> Booking | None:
        statement = (
            select(Booking)
            .options(
                selectinload(Booking.travelers),
                selectinload(Booking.items).selectinload(BookingItem.hotel),
                selectinload(Booking.tour).selectinload(Tour.legs),
            )
            .where(Booking.id == booking_id)
            .with_hint(Booking, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        return self.session.scalars(statement).one_or_none()

    def list(
        self,
        *,
        status: str | None = None,
        organizer_client_id: int | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Booking]:
        statement = select(Booking).options(
            selectinload(Booking.travelers),
            selectinload(Booking.items).selectinload(BookingItem.hotel),
            selectinload(Booking.tour).selectinload(Tour.legs),
        )
        if status is not None:
            statement = statement.where(Booking.status == status)
        if organizer_client_id is not None:
            statement = statement.where(
                Booking.organizer_client_id == organizer_client_id
            )
        statement = (
            statement.order_by(Booking.created_at.desc(), Booking.id.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(self.session.scalars(statement).all())

    def get_traveler(self, booking_id: int, client_id: int) -> BookingTraveler | None:
        statement = select(BookingTraveler).where(
            BookingTraveler.booking_id == booking_id,
            BookingTraveler.client_id == client_id,
        )
        return self.session.scalars(statement).one_or_none()

    def get_items(self, booking_id: int) -> list[BookingItem]:
        statement = (
            select(BookingItem)
            .where(BookingItem.booking_id == booking_id)
            .order_by(BookingItem.id)
        )
        return list(self.session.scalars(statement).all())

    def get_history(self, booking_id: int) -> list[BookingStatusHistory]:
        statement = (
            select(BookingStatusHistory)
            .where(BookingStatusHistory.booking_id == booking_id)
            .order_by(BookingStatusHistory.changed_at, BookingStatusHistory.id)
        )
        return list(self.session.scalars(statement).all())
