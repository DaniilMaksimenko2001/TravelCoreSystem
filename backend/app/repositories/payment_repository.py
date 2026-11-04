from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.booking_model import Booking
from app.models.payment_model import (
    BookingCancellation,
    CancellationRule,
    Payment,
    PaymentRefund,
    PaymentWebhookEvent,
)


class PaymentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, payment_id: int, *, for_update: bool = False) -> Payment | None:
        statement = select(Payment).where(Payment.id == payment_id)
        if for_update:
            statement = statement.with_hint(
                Payment, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql"
            )
        return self.session.scalars(statement).one_or_none()

    def get_by_public_id(self, public_id: str) -> Payment | None:
        statement = select(Payment).where(Payment.public_id == public_id)
        return self.session.scalars(statement).one_or_none()

    def get_for_idempotency_key(
        self, booking_id: int, idempotency_key: str
    ) -> Payment | None:
        statement = select(Payment).where(
            Payment.booking_id == booking_id,
            Payment.idempotency_key == idempotency_key,
        )
        return self.session.scalars(statement).one_or_none()

    def get_pending_for_booking(self, booking_id: int) -> Payment | None:
        statement = (
            select(Payment)
            .where(Payment.booking_id == booking_id, Payment.status == "pending")
            .with_hint(Payment, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        return self.session.scalars(statement).one_or_none()

    def list_for_booking(self, booking_id: int) -> list[Payment]:
        statement = (
            select(Payment)
            .where(Payment.booking_id == booking_id)
            .order_by(Payment.created_at.desc(), Payment.id.desc())
        )
        return list(self.session.scalars(statement).all())

    def list_all(self) -> list[Payment]:
        statement = select(Payment).order_by(Payment.created_at.desc(), Payment.id.desc())
        return list(self.session.scalars(statement).all())

    def get_event(self, source: str, event_id: str) -> PaymentWebhookEvent | None:
        statement = select(PaymentWebhookEvent).where(
            PaymentWebhookEvent.source == source,
            PaymentWebhookEvent.source_event_id == event_id,
        )
        return self.session.scalars(statement).one_or_none()

    def get_booking_for_update(self, booking_id: int) -> Booking | None:
        statement = (
            select(Booking)
            .where(Booking.id == booking_id)
            .with_hint(Booking, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        return self.session.scalars(statement).one_or_none()

    def list_for_booking_for_update(self, booking_id: int) -> list[Payment]:
        statement = (
            select(Payment)
            .where(Payment.booking_id == booking_id)
            .order_by(Payment.id)
            .with_hint(Payment, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
        )
        return list(self.session.scalars(statement).all())

    def get_cancellation(self, booking_id: int) -> BookingCancellation | None:
        return self.session.scalars(
            select(BookingCancellation).where(
                BookingCancellation.booking_id == booking_id
            )
        ).one_or_none()

    def get_applicable_rules(
        self, booking_id: int, tour_id: int
    ) -> list[CancellationRule]:
        statement = select(CancellationRule).where(
            (CancellationRule.booking_id == booking_id)
            | (
                CancellationRule.booking_id.is_(None)
                & (CancellationRule.tour_id == tour_id)
            )
        )
        return list(self.session.scalars(statement).all())

    def get_refund(
        self, refund_id: int, *, for_update: bool = False
    ) -> PaymentRefund | None:
        statement = select(PaymentRefund).where(PaymentRefund.id == refund_id)
        if for_update:
            statement = statement.with_hint(
                PaymentRefund, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql"
            )
        return self.session.scalars(statement).one_or_none()

    def get_refund_for_payment(
        self, payment_id: int, *, for_update: bool = False
    ) -> PaymentRefund | None:
        statement = select(PaymentRefund).where(PaymentRefund.payment_id == payment_id)
        if for_update:
            statement = statement.with_hint(
                PaymentRefund, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql"
            )
        return self.session.scalars(statement).one_or_none()

    def list_refunds_for_payment(self, payment_id: int) -> list[PaymentRefund]:
        statement = (
            select(PaymentRefund)
            .where(PaymentRefund.payment_id == payment_id)
            .order_by(PaymentRefund.created_at, PaymentRefund.id)
        )
        return list(self.session.scalars(statement).all())

    def list_refunds_for_booking(
        self, booking_id: int, *, for_update: bool = False
    ) -> list[PaymentRefund]:
        statement = (
            select(PaymentRefund)
            .where(PaymentRefund.booking_id == booking_id)
            .order_by(PaymentRefund.id)
        )
        if for_update:
            statement = statement.with_hint(
                PaymentRefund, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql"
            )
        return list(self.session.scalars(statement).all())
