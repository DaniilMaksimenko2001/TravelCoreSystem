from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.booking_model import Booking, BookingTraveler
from app.models.tour_model import Tour
from app.repositories.base import BaseRepository


class TourRepository(BaseRepository[Tour]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Tour)

    def search(
        self,
        *,
        country_id: int | None = None,
        search: str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        is_active: bool | None = None,
        tour_type: str | None = None,
        client_id: int | None = None,
        hot_only: bool = False,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Tour]:
        statement = select(Tour).options(selectinload(Tour.legs))
        if country_id is not None:
            statement = statement.where(Tour.country_id == country_id)
        if search:
            statement = statement.where(Tour.name.ilike(f"%{search}%"))
        if min_price is not None:
            statement = statement.where(Tour.base_price >= min_price)
        if max_price is not None:
            statement = statement.where(Tour.base_price <= max_price)
        if is_active is not None:
            statement = statement.where(Tour.is_active == is_active)
        if tour_type is not None:
            statement = statement.where(Tour.type == tour_type)
        if client_id is not None:
            statement = statement.where(Tour.client_id == client_id)
        if hot_only:
            statement = statement.where(
                Tour.type == "hot",
                Tour.is_active.is_(True),
                Tour.hot_until >= date.today(),
            )
        statement = statement.order_by(Tour.id).offset(offset).limit(limit)
        return list(self.session.scalars(statement).all())

    def get(self, tour_id: int) -> Tour | None:
        statement = (
            select(Tour)
            .options(selectinload(Tour.legs))
            .where(Tour.id == tour_id)
        )
        return self.session.scalars(statement).one_or_none()

    def get_for_update(self, tour_id: int) -> Tour | None:
        statement = (
            select(Tour)
            .options(selectinload(Tour.legs))
            .where(Tour.id == tour_id)
            .with_hint(Tour, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        return self.session.scalars(statement).one_or_none()

    def seats_available(self, tour: Tour) -> int | None:
        if tour.type != "hot" or tour.seats_total is None:
            return None
        occupied = self.session.scalar(
            select(func.count(BookingTraveler.id))
            .join(Booking, Booking.id == BookingTraveler.booking_id)
            .where(
                Booking.tour_id == tour.id,
                Booking.status.in_(("awaiting_payment", "confirmed", "completed")),
            )
        ) or 0
        return max(0, tour.seats_total - int(occupied))

    def has_non_cancelled_bookings(self, tour_id: int) -> bool:
        return (
            self.session.scalar(
                select(Booking.id)
                .where(
                    Booking.tour_id == tour_id,
                    Booking.status != "cancelled",
                )
                .limit(1)
            )
            is not None
        )
