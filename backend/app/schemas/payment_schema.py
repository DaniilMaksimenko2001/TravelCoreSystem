from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)


class PaymentStatus(str, Enum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"


class TestPaymentOutcome(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class TestPaymentFailureReason(str, Enum):
    DECLINED = "declined"
    TECHNICAL_FAILURE = "technical_failure"


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class TestPaymentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=128)
    outcome: TestPaymentOutcome
    reason: TestPaymentFailureReason | None = None

    @model_validator(mode="after")
    def validate_failure_reason(self) -> "TestPaymentResult":
        if self.outcome == TestPaymentOutcome.SUCCEEDED and self.reason is not None:
            raise ValueError("reason is only permitted for a failed test payment")
        return self


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_id: int
    public_id: str
    amount: Decimal
    currency: str
    status: PaymentStatus
    is_test: bool
    requires_manual_review: bool
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    completed_at: datetime | None

    @field_serializer("amount", when_used="json")
    def serialize_amount(self, value: Decimal) -> str:
        return format(value, ".2f")


class PaymentResultRead(BaseModel):
    payment: PaymentRead
    booking_status: str
    event_result: str
    duplicate: bool = False


class PaymentEventRead(BaseModel):
    id: int
    source: str
    source_event_id: str
    event_type: str
    payment_id: int
    received_at: datetime
    processing_result: str
    safe_metadata: str | None


class RefundDecision(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


class PaymentRefundCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=1000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class PaymentRefundDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: RefundDecision
    reason: str = Field(min_length=1, max_length=1000)
    approved_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("reason must not be blank")
        return cleaned


class PaymentRefundRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_id: int
    booking_id: int
    cancellation_id: int
    idempotency_key: str
    amount: Decimal
    currency: str
    status: str
    reason: str | None
    is_internal_record: bool
    requires_manual_review: bool
    created_by_user_id: int | None
    decided_by_user_id: int | None
    recorded_by_user_id: int | None
    decision_reason: str | None
    created_at: datetime
    decided_at: datetime | None
    completed_at: datetime | None

    @field_serializer("amount", when_used="json")
    def serialize_amount(self, value: Decimal) -> str:
        return format(value, ".2f")


class PaymentRefundResultRead(BaseModel):
    refund: PaymentRefundRead
    duplicate: bool = False
    actual_transfer_performed: bool = False


class BookingCancellationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_id: int
    original_status: str
    reason: str | None
    requested_by_user_id: int | None
    cancellation_rule_id: int | None
    refund_requires_manual_review: bool
    created_at: datetime
