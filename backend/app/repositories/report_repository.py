from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, extract, func, select
from sqlalchemy.orm import Session

from app.models.booking_model import Booking
from app.models.country_model import Country
from app.models.payment_model import Payment, PaymentRefund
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

    def bookings_by_month(
        self, date_from: date | None, date_to: date | None
    ) -> list[dict]:
        year = extract("year", Booking.created_at)
        month = extract("month", Booking.created_at)
        in_progress = Booking.status.in_(
            ("draft", "visa_pending", "awaiting_payment", "confirmed")
        )
        completed = Booking.status == "completed"
        cancelled = Booking.status == "cancelled"
        expired = Booking.status == "expired"
        statement = select(
            year.label("year"),
            month.label("month"),
            func.count(Booking.id).label("total_bookings"),
            func.coalesce(func.sum(Booking.total_price), Decimal("0.00")).label(
                "total_price"
            ),
            *self._status_aggregates(in_progress, "in_progress"),
            *self._status_aggregates(completed, "completed"),
            *self._status_aggregates(cancelled, "cancelled"),
            *self._status_aggregates(expired, "expired"),
        )
        statement = self._apply_period(statement, date_from, date_to)
        statement = statement.group_by(year, month).order_by(year, month)
        return [dict(row._mapping) for row in self.session.execute(statement)]

    def booking_status_totals(
        self, date_from: date | None, date_to: date | None
    ) -> list[dict]:
        statement = select(
            Booking.status.label("status"),
            func.count(Booking.id).label("booking_count"),
            func.coalesce(func.sum(Booking.total_price), Decimal("0.00")).label(
                "total_price"
            ),
        )
        statement = self._apply_period(statement, date_from, date_to)
        statement = statement.group_by(Booking.status).order_by(Booking.status)
        return [dict(row._mapping) for row in self.session.execute(statement)]

    def net_revenue(
        self, date_from: date | None, date_to: date | None
    ) -> Decimal:
        payments = select(
            func.coalesce(func.sum(Payment.amount), Decimal("0.00"))
        ).join(Booking, Booking.id == Payment.booking_id).where(
            Payment.status == "succeeded"
        )
        payments = self._apply_period(payments, date_from, date_to)

        refunds = select(
            func.coalesce(func.sum(PaymentRefund.amount), Decimal("0.00"))
        ).join(Booking, Booking.id == PaymentRefund.booking_id).where(
            PaymentRefund.status == "recorded"
        )
        refunds = self._apply_period(refunds, date_from, date_to)

        paid = self._as_decimal(self.session.scalar(payments))
        refunded = self._as_decimal(self.session.scalar(refunds))
        return paid - refunded

    def revenue_by_country(
        self,
        date_from: date | None,
        date_to: date | None,
        top_n: int,
    ) -> list[dict]:
        paid_by_booking = (
            select(
                Payment.booking_id.label("booking_id"),
                func.sum(Payment.amount).label("paid_amount"),
            )
            .where(Payment.status == "succeeded")
            .group_by(Payment.booking_id)
            .subquery()
        )
        refunds_by_booking = (
            select(
                PaymentRefund.booking_id.label("booking_id"),
                func.sum(PaymentRefund.amount).label("refunded_amount"),
            )
            .where(PaymentRefund.status == "recorded")
            .group_by(PaymentRefund.booking_id)
            .subquery()
        )
        booking_revenue = (
            func.coalesce(paid_by_booking.c.paid_amount, Decimal("0.00"))
            - func.coalesce(refunds_by_booking.c.refunded_amount, Decimal("0.00"))
        )
        statement = (
            select(
                Country.id.label("country_id"),
                Country.name.label("country_name"),
                func.count(Booking.id).label("bookings_count"),
                func.coalesce(func.sum(booking_revenue), Decimal("0.00")).label(
                    "revenue"
                ),
                Booking.currency.label("currency"),
            )
            .join(Tour, Tour.country_id == Country.id)
            .join(Booking, Booking.tour_id == Tour.id)
            .outerjoin(
                paid_by_booking, paid_by_booking.c.booking_id == Booking.id
            )
            .outerjoin(
                refunds_by_booking,
                refunds_by_booking.c.booking_id == Booking.id,
            )
        )
        statement = self._apply_period(statement, date_from, date_to)
        statement = (
            statement.group_by(Country.id, Country.name, Booking.currency)
            .order_by(func.sum(booking_revenue).desc(), Country.name)
            .limit(top_n)
        )
        return [dict(row._mapping) for row in self.session.execute(statement)]

    @staticmethod
    def _status_aggregates(condition, prefix: str) -> tuple:
        return (
            func.coalesce(
                func.sum(case((condition, 1), else_=0)), 0
            ).label(f"{prefix}_count"),
            func.coalesce(
                func.sum(case((condition, Booking.total_price), else_=Decimal("0.00"))),
                Decimal("0.00"),
            ).label(f"{prefix}_total"),
        )

    @staticmethod
    def _apply_period(statement, date_from: date | None, date_to: date | None):
        if date_from is not None:
            statement = statement.where(
                Booking.created_at >= datetime.combine(date_from, time.min)
            )
        if date_to is not None:
            statement = statement.where(
                Booking.created_at
                < datetime.combine(date_to + timedelta(days=1), time.min)
            )
        return statement

    @staticmethod
    def _as_decimal(value: Decimal | int | float | None) -> Decimal:
        if value is None:
            return Decimal("0.00")
        return value if isinstance(value, Decimal) else Decimal(str(value))
