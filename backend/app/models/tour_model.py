from datetime import date
from decimal import Decimal
from sqlalchemy import Unicode

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    UnicodeText,
)
from sqlalchemy.dialects.mssql import DATE as MSSQLDate
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.tables import Base


class Tour(Base):
    __tablename__ = "tours"
    __table_args__ = (
        CheckConstraint("type IN ('hot', 'custom')", name="ck_tours_type"),
        CheckConstraint(
            "seats_total IS NULL OR seats_total >= 1",
            name="ck_tours_seats_total",
        ),
        CheckConstraint("end_date >= start_date", name="ck_tours_dates"),
        CheckConstraint(
            "(type = 'hot' AND client_id IS NULL AND seats_total IS NOT NULL "
            "AND hot_until IS NOT NULL AND hot_until <= start_date) "
            "OR (type = 'custom' AND client_id IS NOT NULL "
            "AND seats_total IS NULL AND hot_until IS NULL)",
            name="ck_tours_type_fields",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    description: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id"), nullable=True, index=True
    )
    seats_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hot_until: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    start_date: Mapped[date] = mapped_column(MSSQLDate, nullable=False)
    end_date: Mapped[date] = mapped_column(MSSQLDate, nullable=False)

    legs: Mapped[list["TourLeg"]] = relationship(
        back_populates="tour",
        order_by="TourLeg.position",
        cascade="save-update, merge, delete, delete-orphan",
    )
    bookings: Mapped[list["Booking"]] = relationship(back_populates="tour")


class TourLeg(Base):
    __tablename__ = "tour_legs"
    __table_args__ = (
        UniqueConstraint("tour_id", "position", name="uq_tour_legs_tour_position"),
        CheckConstraint("position >= 1", name="ck_tour_legs_position"),
        CheckConstraint(
            "depart_date >= arrive_date", name="ck_tour_legs_dates"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tour_id: Mapped[int] = mapped_column(
        ForeignKey("tours.id"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    city: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    arrive_date: Mapped[date] = mapped_column(MSSQLDate, nullable=False)
    depart_date: Mapped[date] = mapped_column(MSSQLDate, nullable=False)

    tour: Mapped[Tour] = relationship(back_populates="legs")
