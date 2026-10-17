from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Unicode,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.tables import Base
from sqlalchemy.dialects.mssql import DATE as MSSQLDate


PAYMENT_STATUSES = (
    "pending",
    "succeeded",
    "failed",
    "expired",
    "cancelled",
    "refund_pending",
    "refunded",
    "partially_refunded",
)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed', 'expired', "
            "'cancelled', 'refund_pending', 'refunded', 'partially_refunded')",
            name="ck_payments_status",
        ),
        CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
        UniqueConstraint("public_id", name="uq_payments_public_id"),
        Index(
            "uq_payments_pending_booking",
            "booking_id",
            unique=True,
            mssql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index(
            "uq_payments_booking_idempotency_key",
            "booking_id",
            "idempotency_key",
            unique=True,
            mssql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id"), nullable=False, index=True
    )
    public_id: Mapped[str] = mapped_column(String(36), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", index=True
    )
    is_test: Mapped[bool] = mapped_column(default=True, nullable=False)
    requires_manual_review: Mapped[bool] = mapped_column(
        default=False, nullable=False
    )
    test_operation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "source", "source_event_id", name="uq_payment_events_source_event"
        ),
        CheckConstraint(
            "processing_result IN ('processed', 'duplicate', "
            "'late_success_manual_review', 'rejected')",
            name="ck_payment_events_result",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id"), nullable=False, index=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )
    processing_result: Mapped[str] = mapped_column(String(40), nullable=False)
    safe_metadata: Mapped[str | None] = mapped_column(Unicode(1000), nullable=True)


class CancellationRule(Base):
    __tablename__ = "cancellation_rules"
    __table_args__ = (
        CheckConstraint(
            "(booking_id IS NOT NULL AND tour_id IS NULL) OR "
            "(booking_id IS NULL AND tour_id IS NOT NULL)",
            name="ck_cancellation_rules_single_target",
        ),
        CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from",
            name="ck_cancellation_rules_validity_dates",
        ),
        CheckConstraint(
            "days_before_departure_min IS NULL OR days_before_departure_min >= 0",
            name="ck_cancellation_rules_min_days",
        ),
        CheckConstraint(
            "days_before_departure_max IS NULL OR days_before_departure_max >= 0",
            name="ck_cancellation_rules_max_days",
        ),
        CheckConstraint(
            "days_before_departure_max IS NULL OR days_before_departure_min IS NULL "
            "OR days_before_departure_max >= days_before_departure_min",
            name="ck_cancellation_rules_days_order",
        ),
        CheckConstraint(
            "retention_percent IS NULL OR "
            "(retention_percent >= 0 AND retention_percent <= 100)",
            name="ck_cancellation_rules_retention_percent",
        ),
        CheckConstraint(
            "fixed_retention_amount IS NULL OR fixed_retention_amount >= 0",
            name="ck_cancellation_rules_retention_amount",
        ),
        CheckConstraint(
            "retention_percent IS NULL OR fixed_retention_amount IS NULL",
            name="ck_cancellation_rules_single_retention",
        ),
        CheckConstraint(
            "(fixed_retention_amount IS NULL AND fixed_currency IS NULL) OR "
            "(fixed_retention_amount IS NOT NULL AND fixed_currency IS NOT NULL)",
            name="ck_cancellation_rules_fixed_currency",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.id"), nullable=True, index=True
    )
    tour_id: Mapped[int | None] = mapped_column(
        ForeignKey("tours.id"), nullable=True, index=True
    )
    valid_from: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(MSSQLDate, nullable=True)
    days_before_departure_min: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    days_before_departure_max: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    is_cancellation_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    retention_percent: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    fixed_retention_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    fixed_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )


class BookingCancellation(Base):
    __tablename__ = "booking_cancellations"
    __table_args__ = (
        UniqueConstraint("booking_id", name="uq_booking_cancellations_booking"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id"), nullable=False, index=True
    )
    original_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(Unicode(2000), nullable=True)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancellation_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("cancellation_rules.id"), nullable=True
    )
    refund_requires_manual_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )


class PaymentRefund(Base):
    __tablename__ = "payment_refunds"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'recorded', 'cancelled')",
            name="ck_payment_refunds_status",
        ),
        CheckConstraint("amount > 0", name="ck_payment_refunds_amount_positive"),
        UniqueConstraint("payment_id", name="uq_payment_refunds_payment"),
        UniqueConstraint(
            "payment_id",
            "idempotency_key",
            name="uq_payment_refunds_payment_idempotency",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id"), nullable=False, index=True
    )
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id"), nullable=False, index=True
    )
    cancellation_id: Mapped[int] = mapped_column(
        ForeignKey("booking_cancellations.id"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True
    )
    reason: Mapped[str | None] = mapped_column(Unicode(1000), nullable=True)
    is_internal_record: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    requires_manual_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    decided_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    recorded_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Unicode(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow_naive
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
