import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import (
    AlreadyExistsError,
    InvalidStateError,
    NotFoundError,
    PriceChangedError,
)
from app.core.settings import settings
from app.models.booking_model import Booking, BookingStatusHistory
from app.models.hotel_model import Hotel
from app.models.payment_model import Payment, PaymentWebhookEvent
from app.models.payment_model import (
    BookingCancellation,
    CancellationRule,
    PaymentRefund,
)
from app.repositories.booking_repository import BookingRepository
from app.repositories.payment_repository import PaymentRepository
from app.schemas.booking_schema import BookingStep
from app.schemas.payment_schema import (
    PaymentCreate,
    PaymentRefundCreate,
    PaymentRefundDecisionRequest,
    RefundDecision,
    TestPaymentOutcome,
    TestPaymentResult,
)
from app.schemas.flight_schema import FlightOffer
from app.services.booking_service import (
    MAX_PRICE,
    MONEY_QUANTUM,
    BookingService,
    utcnow_naive,
)


TEST_EVENT_SOURCE = "travelcore-test"
PAYMENT_WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class PaymentOperation:
    payment: Payment
    booking_status: str
    event_result: str
    duplicate: bool = False


@dataclass(frozen=True)
class RefundOperation:
    refund: PaymentRefund
    duplicate: bool = False


class PaymentService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = PaymentRepository(session)
        self.booking_repository = BookingRepository(session)

    async def create(
        self,
        booking_id: int,
        data: PaymentCreate,
        actor_user_id: int | None = None,
    ) -> PaymentOperation:
        return await run_in_threadpool(
            self._create_sync, booking_id, data, actor_user_id
        )

    def _create_sync(
        self,
        booking_id: int,
        data: PaymentCreate,
        actor_user_id: int | None,
    ) -> PaymentOperation:
        try:
            booking = self._require_booking_for_update(booking_id)
            if not settings.payments_test_mode:
                raise InvalidStateError(
                    "Test payments are disabled on this server"
                )
            if data.idempotency_key:
                previous = self.repository.get_for_idempotency_key(
                    booking_id, data.idempotency_key
                )
                if previous is not None:
                    return PaymentOperation(
                        previous, booking.status, "idempotent_replay", True
                    )

            pending = self.repository.get_pending_for_booking(booking_id)
            if pending is not None:
                if pending.expires_at <= utcnow_naive():
                    self._expire_locked(pending, booking)
                    self.session.commit()
                    raise InvalidStateError(
                        "The payment attempt expired; the booking can no longer be paid"
                    )
                if booking.status != "awaiting_payment":
                    raise InvalidStateError(
                        "The pending payment attempt is not attached to an awaiting-payment booking"
                    )
                return PaymentOperation(
                    pending, booking.status, "pending_attempt_reused", True
                )

            if booking.status != "draft":
                raise InvalidStateError(
                    f"Cannot create a payment for booking status '{booking.status}'"
                )
            if booking.current_step != BookingStep.PAYMENT.value:
                raise InvalidStateError(
                    "The booking must be on the payment step before creating a payment"
                )
            amount = self._validate_booking_for_payment(booking)

            payment = Payment(
                booking_id=booking.id,
                public_id=str(uuid.uuid4()),
                idempotency_key=data.idempotency_key,
                amount=amount,
                currency=booking.currency,
                status="pending",
                is_test=True,
                requires_manual_review=False,
                expires_at=utcnow_naive() + PAYMENT_WINDOW,
            )
            self.session.add(payment)
            self.session.flush()
            old_status = booking.status
            booking.status = "awaiting_payment"
            self._record_booking_status(
                booking,
                old_status,
                "awaiting_payment",
                "Test payment attempt created",
                actor_user_id,
            )
            self.session.commit()
            return PaymentOperation(
                self._require_payment(payment.id),
                "awaiting_payment",
                "created",
            )
        except IntegrityError as exc:
            self.session.rollback()
            concurrent = self.repository.get_pending_for_booking(booking_id)
            if concurrent is not None:
                return PaymentOperation(
                    concurrent, "awaiting_payment", "pending_attempt_reused", True
                )
            raise AlreadyExistsError(
                "A conflicting payment attempt already exists"
            ) from exc
        except Exception:
            self.session.rollback()
            raise

    async def list_for_booking(self, booking_id: int) -> list[Payment]:
        return await run_in_threadpool(self._list_for_booking_sync, booking_id)

    async def list_all(self) -> list[Payment]:
        return await run_in_threadpool(self.repository.list_all)

    def _list_for_booking_sync(self, booking_id: int) -> list[Payment]:
        if self.session.get(Booking, booking_id) is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        return self.repository.list_for_booking(booking_id)

    async def get(self, payment_id: int) -> PaymentOperation:
        return await run_in_threadpool(self._get_sync, payment_id)

    def _get_sync(self, payment_id: int) -> PaymentOperation:
        payment = self._require_payment(payment_id)
        booking = self.session.get(Booking, payment.booking_id)
        if booking is None:
            raise NotFoundError("The payment booking was not found")
        return PaymentOperation(payment, booking.status, "retrieved")

    async def process_test_result(
        self, payment_id: int, data: TestPaymentResult
    ) -> PaymentOperation:
        return await run_in_threadpool(
            self._process_test_result_sync, payment_id, data
        )

    def _process_test_result_sync(
        self, payment_id: int, data: TestPaymentResult
    ) -> PaymentOperation:
        if not settings.payments_test_mode:
            raise InvalidStateError(
                "Test payment simulation is disabled on this server"
            )
        payment = self.repository.get(payment_id)
        if payment is None:
            raise NotFoundError(f"Payment with id {payment_id} was not found")
        if not payment.is_test:
            raise InvalidStateError("Only test payments accept simulated results")
        try:
            booking = self._require_booking_for_update(payment.booking_id)
            payment = self.repository.get(payment_id, for_update=True)
            if payment is None or payment.booking_id != booking.id:
                raise NotFoundError(f"Payment with id {payment_id} was not found")
            existing_event = self.repository.get_event(
                TEST_EVENT_SOURCE, data.event_id
            )
            if existing_event is not None:
                if (
                    existing_event.payment_id != payment.id
                    or existing_event.event_type != data.outcome.value
                ):
                    raise InvalidStateError(
                        "The event identifier was already used for a different result"
                    )
                self.session.rollback()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    self.session.get(Booking, booking.id).status,
                    existing_event.processing_result,
                    True,
                )

            if payment.status != "pending":
                if (
                    payment.status in {"expired", "cancelled"}
                    and data.outcome == TestPaymentOutcome.SUCCEEDED
                ):
                    payment.status = "succeeded"
                    payment.completed_at = utcnow_naive()
                    payment.test_operation_id = str(uuid.uuid4())
                    payment.requires_manual_review = True
                    self._record_event(
                        payment,
                        data,
                        processing_result="late_success_manual_review",
                    )
                    self.session.commit()
                    return PaymentOperation(
                        self._require_payment(payment.id),
                        booking.status,
                        "late_success_manual_review",
                    )
                result = self._record_event(
                    payment,
                    data,
                    processing_result="rejected",
                )
                self.session.commit()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    booking.status,
                    result.processing_result,
                )

            now = utcnow_naive()
            if payment.expires_at <= now and data.outcome == TestPaymentOutcome.FAILED:
                self._expire_locked(payment, booking)
                self._record_event(payment, data, processing_result="processed")
                self.session.commit()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    booking.status,
                    "processed",
                )
            if data.outcome == TestPaymentOutcome.FAILED:
                payment.status = "failed"
                payment.completed_at = now
                payment.test_operation_id = str(uuid.uuid4())
                if booking.status == "awaiting_payment":
                    old_status = booking.status
                    booking.status = "draft"
                    self._record_booking_status(
                        booking,
                        old_status,
                        "draft",
                        "Test payment failed; another attempt is allowed",
                    )
                self._record_event(payment, data, processing_result="processed")
                self.session.commit()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    booking.status,
                    "processed",
                )

            late = (
                payment.expires_at <= now
                or booking.status in {"expired", "cancelled"}
                or booking.status != "awaiting_payment"
            )
            if payment.expires_at <= now and booking.status == "awaiting_payment":
                self._expire_locked(payment, booking)
                payment.status = "succeeded"
                payment.completed_at = now
                payment.test_operation_id = str(uuid.uuid4())
                payment.requires_manual_review = True
                self._record_event(
                    payment,
                    data,
                    processing_result="late_success_manual_review",
                )
                self.session.commit()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    "expired",
                    "late_success_manual_review",
                )

            if late:
                payment.status = "succeeded"
                payment.completed_at = now
                payment.test_operation_id = str(uuid.uuid4())
                payment.requires_manual_review = True
                self._record_event(
                    payment,
                    data,
                    processing_result="late_success_manual_review",
                )
                self.session.commit()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    booking.status,
                    "late_success_manual_review",
                )

            try:
                current_amount = self._validate_booking_for_payment(booking)
                if (
                    current_amount != payment.amount
                    or booking.currency != payment.currency
                ):
                    raise PriceChangedError(payment.amount, current_amount)
            except (InvalidStateError, PriceChangedError):
                payment.status = "succeeded"
                payment.completed_at = now
                payment.test_operation_id = str(uuid.uuid4())
                payment.requires_manual_review = True
                self._record_event(
                    payment,
                    data,
                    processing_result="late_success_manual_review",
                )
                self.session.commit()
                return PaymentOperation(
                    self._require_payment(payment.id),
                    booking.status,
                    "late_success_manual_review",
                )

            payment.status = "succeeded"
            payment.completed_at = now
            payment.test_operation_id = str(uuid.uuid4())
            old_status = booking.status
            booking.status = "confirmed"
            booking.current_step = BookingStep.DOCUMENTS.value
            self._record_booking_status(
                booking, old_status, "confirmed", "Test payment succeeded"
            )
            self._record_event(payment, data, processing_result="processed")
            self.session.commit()
            return PaymentOperation(
                self._require_payment(payment.id),
                "confirmed",
                "processed",
            )
        except IntegrityError as exc:
            self.session.rollback()
            existing_event = self.repository.get_event(
                TEST_EVENT_SOURCE, data.event_id
            )
            if existing_event is not None:
                if (
                    existing_event.payment_id == payment_id
                    and existing_event.event_type == data.outcome.value
                ):
                    return self._get_sync(payment_id)
                raise InvalidStateError(
                    "The event identifier was already used for a different result"
                ) from exc
            raise
        except Exception:
            self.session.rollback()
            raise

    async def expire(self, payment_id: int) -> PaymentOperation:
        return await run_in_threadpool(self._expire_sync, payment_id)

    def _expire_sync(self, payment_id: int) -> PaymentOperation:
        try:
            payment = self.repository.get(payment_id)
            if payment is None:
                raise NotFoundError(f"Payment with id {payment_id} was not found")
            booking = self._require_booking_for_update(payment.booking_id)
            payment = self.repository.get(payment_id, for_update=True)
            if payment is None or payment.booking_id != booking.id:
                raise NotFoundError(f"Payment with id {payment_id} was not found")
            if payment.status == "expired":
                self.session.rollback()
                return PaymentOperation(payment, booking.status, "already_expired", True)
            if payment.status != "pending":
                raise InvalidStateError(
                    f"Cannot expire a payment in status '{payment.status}'"
                )
            if payment.expires_at > utcnow_naive():
                raise InvalidStateError("The payment expiration time has not passed")
            self._expire_locked(payment, booking)
            self.session.commit()
            return PaymentOperation(
                self._require_payment(payment.id),
                booking.status,
                "expired",
            )
        except Exception:
            self.session.rollback()
            raise

    async def create_refund(
        self,
        payment_id: int,
        data: PaymentRefundCreate,
        actor_user_id: int | None,
    ) -> RefundOperation:
        return await run_in_threadpool(
            self._create_refund_sync, payment_id, data, actor_user_id
        )

    def _create_refund_sync(
        self,
        payment_id: int,
        data: PaymentRefundCreate,
        actor_user_id: int | None,
    ) -> RefundOperation:
        try:
            initial_payment = self.repository.get(payment_id)
            if initial_payment is None:
                raise NotFoundError(f"Payment with id {payment_id} was not found")
            booking = self._require_booking_for_update(initial_payment.booking_id)
            locked_payments = self.repository.list_for_booking_for_update(booking.id)
            payment = next(
                (item for item in locked_payments if item.id == payment_id), None
            )
            if payment is None:
                raise NotFoundError(f"Payment with id {payment_id} was not found")
            cancellation = self.repository.get_cancellation(booking.id)
            if cancellation is None or booking.status != "cancelled":
                raise InvalidStateError(
                    "A booking must be cancelled before creating a refund operation"
                )
            existing = self.repository.get_refund_for_payment(payment.id)
            if existing is not None:
                if existing.idempotency_key == data.idempotency_key:
                    self.session.rollback()
                    return RefundOperation(
                        self.repository.get_refund(existing.id), True
                    )
                raise AlreadyExistsError(
                    "A refund operation already exists for this payment"
                )
            if payment.status != "succeeded":
                raise InvalidStateError(
                    "Only a successful payment can have a refund operation"
                )
            if payment.requires_manual_review:
                raise InvalidStateError(
                    "A payment requiring manual review cannot be refunded automatically"
                )

            rule = (
                self.session.get(
                    CancellationRule, cancellation.cancellation_rule_id
                )
                if cancellation.cancellation_rule_id is not None
                else None
            )
            requires_manual_review = rule is None
            retention = Decimal("0.00")
            successful_payments = sorted(
                (item for item in locked_payments if item.status == "succeeded"),
                key=lambda item: item.id,
            )
            if any(item.currency != payment.currency for item in successful_payments):
                raise InvalidStateError(
                    "Successful payments use incompatible currencies"
                )
            if rule is not None:
                if not rule.is_cancellation_allowed:
                    raise InvalidStateError(
                        "The applicable cancellation rule does not permit a refund"
                    )
                if rule.fixed_retention_amount is not None:
                    if rule.fixed_currency != payment.currency:
                        raise InvalidStateError(
                            "Cancellation retention currency does not match the payment"
                        )
                    total_paid = sum(
                        (item.amount for item in successful_payments), Decimal("0.00")
                    )
                    if rule.fixed_retention_amount > total_paid:
                        raise InvalidStateError(
                            "Cancellation retention exceeds the successful payment total"
                        )
                    earlier_paid = sum(
                        (
                            item.amount
                            for item in successful_payments
                            if item.id < payment.id
                        ),
                        Decimal("0.00"),
                    )
                    retention = min(
                        payment.amount,
                        max(
                            Decimal("0.00"),
                            rule.fixed_retention_amount - earlier_paid,
                        ),
                    )
                elif rule.retention_percent is not None:
                    retention = (payment.amount * rule.retention_percent / Decimal("100")).quantize(
                        MONEY_QUANTUM, rounding=ROUND_HALF_UP
                    )
                if retention > payment.amount:
                    raise InvalidStateError(
                        "Cancellation retention exceeds the successful payment amount"
                    )
            refund_amount = (payment.amount - retention).quantize(
                MONEY_QUANTUM, rounding=ROUND_HALF_UP
            )
            if refund_amount <= 0:
                raise InvalidStateError(
                    "The applicable cancellation rule leaves no refundable amount"
                )
            refund = PaymentRefund(
                payment_id=payment.id,
                booking_id=booking.id,
                cancellation_id=cancellation.id,
                idempotency_key=data.idempotency_key,
                amount=refund_amount,
                currency=payment.currency,
                status="pending",
                reason=data.reason,
                is_internal_record=True,
                requires_manual_review=requires_manual_review,
                created_by_user_id=actor_user_id,
            )
            self.session.add(refund)
            self.session.flush()
            self._record_refund_event(
                refund,
                event_suffix="created",
                event_type="refund_created",
                actor_user_id=actor_user_id,
            )
            self.session.commit()
            return RefundOperation(self.repository.get_refund(refund.id))
        except IntegrityError as exc:
            self.session.rollback()
            existing = self.repository.get_refund_for_payment(payment_id)
            if existing is not None and existing.idempotency_key == data.idempotency_key:
                return RefundOperation(existing, True)
            raise AlreadyExistsError(
                "A refund operation already exists for this payment"
            ) from exc
        except Exception:
            self.session.rollback()
            raise

    async def refunds_for_payment(self, payment_id: int) -> list[PaymentRefund]:
        return await run_in_threadpool(self._refunds_for_payment_sync, payment_id)

    def _refunds_for_payment_sync(self, payment_id: int) -> list[PaymentRefund]:
        if self.repository.get(payment_id) is None:
            raise NotFoundError(f"Payment with id {payment_id} was not found")
        return self.repository.list_refunds_for_payment(payment_id)

    async def get_refund(self, refund_id: int) -> PaymentRefund:
        return await run_in_threadpool(self._get_refund_sync, refund_id)

    def _get_refund_sync(self, refund_id: int) -> PaymentRefund:
        refund = self.repository.get_refund(refund_id)
        if refund is None:
            raise NotFoundError(f"Refund with id {refund_id} was not found")
        return refund

    async def decide_refund(
        self,
        refund_id: int,
        data: PaymentRefundDecisionRequest,
        actor_user_id: int | None,
    ) -> RefundOperation:
        return await run_in_threadpool(
            self._decide_refund_sync, refund_id, data, actor_user_id
        )

    def _decide_refund_sync(
        self,
        refund_id: int,
        data: PaymentRefundDecisionRequest,
        actor_user_id: int | None,
    ) -> RefundOperation:
        try:
            refund = self.repository.get_refund(refund_id)
            if refund is None:
                raise NotFoundError(f"Refund with id {refund_id} was not found")
            booking = self._require_booking_for_update(refund.booking_id)
            self.repository.get(refund.payment_id, for_update=True)
            refund = self.repository.get_refund(refund_id, for_update=True)
            if refund is None:
                raise NotFoundError(f"Refund with id {refund_id} was not found")
            payment = self.repository.get(refund.payment_id)
            if payment is None:
                raise NotFoundError(
                    f"Payment with id {refund.payment_id} was not found"
                )
            if (
                payment.status != "succeeded"
                or refund.amount > payment.amount
                or refund.currency != payment.currency
            ):
                raise InvalidStateError(
                    "The refund no longer matches the successful payment amount and currency"
                )
            expected_status = (
                "approved"
                if data.decision == RefundDecision.APPROVE
                else "rejected"
            )
            if (
                refund.status == expected_status
                or (
                    expected_status == "approved"
                    and refund.status == "recorded"
                )
            ):
                self.session.rollback()
                return RefundOperation(self._get_refund_sync(refund_id), True)
            if refund.status != "pending":
                raise InvalidStateError(
                    f"Cannot decide a refund in status '{refund.status}'"
                )
            if booking.status != "cancelled":
                raise InvalidStateError(
                    "Refund decisions require a cancelled booking"
                )
            if data.decision == RefundDecision.REJECT:
                if data.approved_amount is not None:
                    raise InvalidStateError(
                        "A rejected refund cannot include an approved amount"
                    )
            elif refund.requires_manual_review:
                if data.approved_amount is None:
                    raise InvalidStateError(
                        "A manually reviewed refund requires an explicit manager-approved amount"
                    )
                if data.approved_amount > refund.amount:
                    raise InvalidStateError(
                        "The manager-approved amount exceeds the calculated payment cap"
                    )
                refund.amount = data.approved_amount
            elif data.approved_amount is not None:
                raise InvalidStateError(
                    "The approved amount is determined by the applicable cancellation rule"
                )
            refund.status = expected_status
            refund.decided_by_user_id = actor_user_id
            refund.decided_at = utcnow_naive()
            refund.decision_reason = data.reason
            self._record_refund_event(
                refund,
                event_suffix=expected_status,
                event_type=f"refund_{expected_status}",
                actor_user_id=actor_user_id,
            )
            self.session.commit()
            return RefundOperation(self.repository.get_refund(refund.id))
        except Exception:
            self.session.rollback()
            raise

    async def record_refund(
        self, refund_id: int, actor_user_id: int | None
    ) -> RefundOperation:
        return await run_in_threadpool(
            self._record_refund_sync, refund_id, actor_user_id
        )

    def _record_refund_sync(
        self, refund_id: int, actor_user_id: int | None
    ) -> RefundOperation:
        try:
            refund = self.repository.get_refund(refund_id)
            if refund is None:
                raise NotFoundError(f"Refund with id {refund_id} was not found")
            booking = self._require_booking_for_update(refund.booking_id)
            payment = self.repository.get(refund.payment_id, for_update=True)
            refund = self.repository.get_refund(refund_id, for_update=True)
            if refund is None:
                raise NotFoundError(f"Refund with id {refund_id} was not found")
            if payment is None:
                raise NotFoundError(
                    f"Payment with id {refund.payment_id} was not found"
                )
            if refund.status == "recorded":
                self.session.rollback()
                return RefundOperation(self._get_refund_sync(refund_id), True)
            if refund.status != "approved":
                raise InvalidStateError(
                    f"Only an approved refund can be recorded (current status: {refund.status})"
                )
            if booking.status != "cancelled":
                raise InvalidStateError(
                    "Refund recording requires a cancelled booking"
                )
            if (
                payment.status != "succeeded"
                or refund.amount > payment.amount
                or refund.currency != payment.currency
            ):
                raise InvalidStateError(
                    "The refund no longer matches the successful payment amount and currency"
                )
            refund.status = "recorded"
            refund.recorded_by_user_id = actor_user_id
            refund.completed_at = utcnow_naive()
            self._record_refund_event(
                refund,
                event_suffix="recorded",
                event_type="refund_recorded",
                actor_user_id=actor_user_id,
            )
            self.session.commit()
            return RefundOperation(self.repository.get_refund(refund.id))
        except Exception:
            self.session.rollback()
            raise

    def _expire_locked(self, payment: Payment, booking: Booking) -> None:
        if payment.status != "pending":
            return
        payment.status = "expired"
        payment.completed_at = utcnow_naive()
        if booking.status == "awaiting_payment":
            old_status = booking.status
            booking.status = "expired"
            self._record_booking_status(
                booking, old_status, "expired", "Payment window expired"
            )

    def _validate_booking_for_payment(self, booking: Booking) -> Decimal:
        booking = self.booking_repository.get(booking.id) or booking
        if not booking.travelers:
            raise InvalidStateError(
                "At least one traveler is required before payment"
            )
        booking_service = BookingService(self.session)
        tour = booking_service._active_tour(booking.tour_id)
        if not booking_service._payment_visa_clearance_satisfied(booking):
            raise InvalidStateError(
                "A required visa case must be approved before payment"
            )
        if booking.departure_date is None or booking.return_date is None:
            raise InvalidStateError(
                "Booking departure and return dates are required before payment"
            )
        if (
            booking.departure_date < tour.start_date
            or booking.return_date > tour.end_date
            or booking.return_date < booking.departure_date
        ):
            raise InvalidStateError(
                "Booking dates are outside the selected tour dates"
            )

        currencies = {booking.currency}
        if not self._valid_currency(booking.currency):
            raise InvalidStateError("The booking currency is invalid")

        traveler_count = len(booking.travelers)
        current_total = Decimal(tour.base_price * traveler_count).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        if current_total > MAX_PRICE:
            raise InvalidStateError("The calculated booking price exceeds the limit")

        tour_items = [item for item in booking.items if item.item_type == "tour"]
        if len(tour_items) != 1:
            raise InvalidStateError("The booking tour price item is missing or duplicated")
        tour_item = tour_items[0]
        if (
            tour_item.quantity != traveler_count
            or tour_item.unit_price != tour.base_price
            or tour_item.line_total != current_total
        ):
            raise PriceChangedError(booking.total_price, current_total)
        for item in booking.items:
            currencies.add(item.currency)
            if item.item_type == "flight":
                offer = FlightOffer.model_validate_json(item.flight_snapshot or "")
                expires_at = offer.expires_at
                if expires_at is not None and expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if offer.price_check_status == "expired" or (
                    expires_at is not None
                    and expires_at <= datetime.now(timezone.utc)
                ):
                    raise InvalidStateError(
                        f"Flight offer for booking item {item.id} has expired"
                    )
                test_snapshot_allowed = (
                    settings.flights_test_payment_enabled
                    and offer.provider in {"manual", "travelpayouts"}
                )
                externally_verified = (
                    offer.price_check_status == "verified" and not offer.is_cached
                )
                if not test_snapshot_allowed and not externally_verified:
                    raise InvalidStateError(
                        "Unverified flight prices are not allowed for payment"
                    )
                traveler_ids = {traveler.id for traveler in booking.travelers}
                if (
                    item.quantity != 1
                    or item.traveler_id not in traveler_ids
                    or item.unit_price != offer.total_price
                    or item.line_total != offer.total_price
                    or item.currency != offer.currency
                ):
                    raise PriceChangedError(
                        booking.total_price,
                        current_total + offer.total_price,
                    )
                current_total += offer.total_price
                continue
            if item.item_type != "hotel":
                continue
            hotel = self.session.get(Hotel, item.hotel_id)
            if hotel is None or not hotel.is_active:
                raise InvalidStateError(
                    f"Hotel for booking item {item.id} is no longer available"
                )
            if (
                item.check_in is None
                or item.check_out is None
                or item.rooms is None
                or item.check_out <= item.check_in
                or item.rooms < 1
                or item.check_in < booking.departure_date
                or item.check_out > booking.return_date
            ):
                raise InvalidStateError(
                    f"Hotel dates or room count for booking item {item.id} are invalid"
                )
            quantity = (item.check_out - item.check_in).days * item.rooms
            expected_total = (hotel.price_per_night * quantity).quantize(
                MONEY_QUANTUM, rounding=ROUND_HALF_UP
            )
            if (
                item.unit_price != hotel.price_per_night
                or item.quantity != quantity
                or item.line_total != expected_total
            ):
                raise PriceChangedError(
                    booking.total_price,
                    current_total + expected_total,
                )
            current_total += expected_total

        if len(currencies) != 1:
            raise InvalidStateError(
                "Booking items use incompatible currencies; conversion is unsupported"
            )
        if booking.total_price != current_total:
            raise PriceChangedError(booking.total_price, current_total)
        if current_total <= 0 or current_total > MAX_PRICE:
            raise InvalidStateError("The calculated payment amount is invalid")
        return current_total

    @staticmethod
    def _valid_currency(currency: str) -> bool:
        return (
            len(currency) == 3
            and currency.isascii()
            and currency.isalpha()
            and currency.isupper()
        )

    def _record_event(
        self,
        payment: Payment,
        data: TestPaymentResult,
        *,
        processing_result: str,
    ) -> PaymentWebhookEvent:
        safe_metadata = {
            "outcome": data.outcome.value,
            "reason": data.reason.value if data.reason else None,
        }
        event = PaymentWebhookEvent(
            source=TEST_EVENT_SOURCE,
            source_event_id=data.event_id,
            event_type=data.outcome.value,
            payment_id=payment.id,
            processing_result=processing_result,
            safe_metadata=json.dumps(safe_metadata, separators=(",", ":")),
        )
        self.session.add(event)
        return event

    def _record_refund_event(
        self,
        refund: PaymentRefund,
        *,
        event_suffix: str,
        event_type: str,
        actor_user_id: int | None,
    ) -> None:
        self.session.add(
            PaymentWebhookEvent(
                source="internal-refund",
                source_event_id=f"refund-{refund.id}-{event_suffix}",
                event_type=event_type,
                payment_id=refund.payment_id,
                processing_result="processed",
                safe_metadata=json.dumps(
                    {
                        "refund_id": refund.id,
                        "actor_user_id": actor_user_id,
                    },
                    separators=(",", ":"),
                ),
            )
        )

    def _record_booking_status(
        self,
        booking: Booking,
        old_status: str,
        new_status: str,
        reason: str,
        actor_user_id: int | None = None,
    ) -> None:
        self.session.add(
            BookingStatusHistory(
                booking_id=booking.id,
                old_status=old_status,
                new_status=new_status,
                actor_user_id=actor_user_id,
                reason=reason,
            )
        )

    def _require_booking_for_update(self, booking_id: int) -> Booking:
        booking = self.booking_repository.get_for_update(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        return booking

    def _require_payment(self, payment_id: int) -> Payment:
        payment = self.repository.get(payment_id)
        if payment is None:
            raise NotFoundError(f"Payment with id {payment_id} was not found")
        return payment
