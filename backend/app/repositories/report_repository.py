from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.booking_model import Booking
from app.models.country_model import Country
from app.models.tour_model import Tour


class ReportRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def bookings_by_country(
        self, date_from: date | None, date_to: date | None
    ) -> list[dict]:
        statement = (
            select(
                Country.id.label("country_id"),
                Country.name.label("country_name"),
                func.count(Booking.id).label("bookings_total"),
                func.sum(
                    case((Booking.status == "confirmed", 1), else_=0)
                ).label("bookings_confirmed"),
                func.sum(
                    case((Booking.status == "cancelled", 1), else_=0)
                ).label("bookings_cancelled"),
                func.coalesce(
                    func.sum(
                        case(
                            (Booking.status == "confirmed", Booking.total_price),
                            else_=Decimal("0.00"),
                        )
                    ),
                    Decimal("0.00"),
                ).label("revenue"),
                Booking.currency.label("currency"),
            )
            .join(Tour, Tour.country_id == Country.id)
            .join(Booking, Booking.tour_id == Tour.id)
        )
        if date_from is not None:
            statement = statement.where(
                Booking.created_at >= datetime.combine(date_from, time.min)
            )
        if date_to is not None:
            statement = statement.where(
                Booking.created_at
                < datetime.combine(date_to + timedelta(days=1), time.min)
            )

        statement = statement.group_by(
            Country.id, Country.name, Booking.currency
        ).order_by(Country.name, Booking.currency)
        return [dict(row._mapping) for row in self.session.execute(statement)]
