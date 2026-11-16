from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.mssql import DATE as MSSQLDate

from app.db.tables import Base


BOOKING_STATUSES = (
    "draft",
    "visa_pending",
    "awaiting_payment",
    "confirmed",
    "completed",
    "expired",
    "cancelled",
)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'visa_pending', 'awaiting_payment', "
            "'confirmed', 'completed', 'expired', 'cancelled')",
            name="ck_bookings_status",
        ),
        CheckConstraint("total_price >= 0", name="ck_bookings_total_price_nonnegative"),
        CheckConstraint("resume_count >= 0", name="ck_bookings_resume_count_nonnegative"),
        CheckConstraint(
            "return_date IS NULL OR departure_date IS NULL "
            "OR return_date >= departure_date",
            name="ck_bookings_dates_order",
        ),
        CheckConstraint(
            "current_step IN ('tour', 'travelers', 'hotels', 'flights', "
            "'visa', 'review', 'payment', 'documents')",
            name="ck_bookings_current_step",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    organizer_client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id"), nullable=False, index=True
    )
    tour_id: Mapped[int] = mapped_column(
        ForeignKey("tours.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft", index=True
    )
    current_step: Mapped[str] = mapped_column(
        String(30), nullable=False, default="tour"
    )
    total_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="RUB")
    departure_date: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    return_date: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    suspension_reason: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    suspended_from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resume_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    travelers: Mapped[list["BookingTraveler"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan", passive_deletes=True
    )
    items: Mapped[list["BookingItem"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan", passive_deletes=True
    )
    tour: Mapped["Tour"] = relationship(back_populates="bookings")

    @property
    def warnings(self) -> list[str]:
        warnings: list[str] = []
        stays = sorted(
            (item.check_in, item.check_out)
            for item in self.items
            if item.item_type == "hotel"
            and item.check_in is not None
            and item.check_out is not None
        )
        warnings.extend(
            f"Gap between hotel stays: {previous[1]} to {following[0]}."
            for previous, following in zip(stays, stays[1:])
            if following[0] > previous[1]
        )
        legs = self.tour.legs if self.tour is not None else []
        if legs:
            for item in self.items:
                if (
                    item.item_type != "hotel"
                    or item.check_in is None
                    or item.check_out is None
                    or item.hotel is None
                ):
                    continue
                relevant_legs = [
                    leg
                    for leg in legs
                    if leg.arrive_date < item.check_out
                    and leg.depart_date > item.check_in
                ]
                if not any(
                    leg.country_id == item.hotel.country_id
                    and leg.city.casefold() == item.hotel.city.casefold()
                    for leg in relevant_legs
                ):
                    warnings.append(
                        f"Hotel item {item.id} location does not match a tour stop "
                        "during the stay."
                    )
        return warnings


class BookingTraveler(Base):
    __tablename__ = "booking_travelers"
    __table_args__ = (
        UniqueConstraint(
            "booking_id", "client_id", name="uq_booking_travelers_booking_client"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id"), nullable=False, index=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)

    booking: Mapped[Booking] = relationship(back_populates="travelers")


class BookingItem(Base):
    __tablename__ = "booking_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_booking_items_quantity_positive"),
        CheckConstraint(
            "unit_price >= 0 AND line_total >= 0",
            name="ck_booking_items_prices_nonnegative",
        ),
        CheckConstraint(
            "item_type IN ('tour', 'hotel', 'flight')",
            name="ck_booking_items_type",
        ),
        CheckConstraint(
            "(item_type = 'hotel' AND hotel_id IS NOT NULL "
            "AND check_in IS NOT NULL AND check_out IS NOT NULL "
            "AND check_out > check_in AND rooms IS NOT NULL AND rooms >= 1) "
            "OR (item_type IN ('tour', 'flight') AND hotel_id IS NULL "
            "AND check_in IS NULL AND check_out IS NULL AND rooms IS NULL)",
            name="ck_booking_items_hotel_fields",
        ),
        CheckConstraint(
            "(item_type = 'flight' AND flight_snapshot IS NOT NULL) "
            "OR (item_type IN ('tour', 'hotel') AND flight_snapshot IS NULL)",
            name="ck_booking_items_flight_snapshot",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    traveler_id: Mapped[int | None] = mapped_column(
        ForeignKey("booking_travelers.id"), nullable=True, index=True
    )
    item_type: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str] = mapped_column(Unicode(200), nullable=False)
    reference_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    hotel_id: Mapped[int | None] = mapped_column(
        ForeignKey("hotels.id"), nullable=True, index=True
    )
    check_in: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    check_out: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    rooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flight_snapshot: Mapped[str | None] = mapped_column(Unicode, nullable=True)

    booking: Mapped[Booking] = relationship(back_populates="items")
    hotel: Mapped["Hotel | None"] = relationship()


class BookingStatusHistory(Base):
    __tablename__ = "booking_status_history"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    old_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    changed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    reason: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
