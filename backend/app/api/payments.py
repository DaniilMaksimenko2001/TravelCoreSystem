from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import (
    AlreadyExistsError,
    InvalidStateError,
    NotFoundError,
    PriceChangedError,
)
from app.models.user_model import User
from app.schemas.payment_schema import (
    PaymentRefundCreate,
    PaymentRefundDecisionRequest,
    PaymentRefundRead,
    PaymentRefundResultRead,
    PaymentRead,
    PaymentResultRead,
    TestPaymentResult,
    PaymentCreate,
)
from app.services.payment_service import (
    PaymentOperation,
    PaymentService,
    RefundOperation,
)


router = APIRouter(tags=["Payments"])
payment_access = Depends(require_role("admin", "manager"))


@router.get(
    "/payments",
    response_model=list[PaymentRead],
    dependencies=[payment_access],
)
async def list_payments(session: Session = Depends(get_db)) -> list[PaymentRead]:
    payments = await PaymentService(session).list_all()
    return [PaymentRead.model_validate(payment) for payment in payments]


def _raise_payment_error(exc: Exception) -> None:
    if isinstance(exc, NotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    if isinstance(exc, PriceChangedError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": str(exc),
                "previous_price": str(exc.previous_price),
                "current_price": str(exc.current_price),
                "requires_explicit_confirmation": True,
            },
        ) from exc
    if isinstance(exc, (InvalidStateError, AlreadyExistsError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    raise exc


def _result(operation: PaymentOperation) -> PaymentResultRead:
    return PaymentResultRead(
        payment=PaymentRead.model_validate(operation.payment),
        booking_status=operation.booking_status,
        event_result=operation.event_result,
        duplicate=operation.duplicate,
    )


def _refund_result(operation: RefundOperation) -> PaymentRefundResultRead:
    return PaymentRefundResultRead(
        refund=PaymentRefundRead.model_validate(operation.refund),
        duplicate=operation.duplicate,
    )


@router.post(
    "/bookings/{booking_id}/payments",
    response_model=PaymentResultRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[payment_access],
)
async def create_booking_payment(
    booking_id: int,
    data: PaymentCreate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> PaymentResultRead:
    try:
        operation = await PaymentService(session).create(
            booking_id, data, getattr(user, "id", None)
        )
    except (NotFoundError, InvalidStateError, AlreadyExistsError, PriceChangedError) as exc:
        _raise_payment_error(exc)
    return _result(operation)


@router.get(
    "/bookings/{booking_id}/payments",
    response_model=list[PaymentRead],
    dependencies=[payment_access],
)
async def list_booking_payments(
    booking_id: int, session: Session = Depends(get_db)
) -> list[PaymentRead]:
    try:
        payments = await PaymentService(session).list_for_booking(booking_id)
    except NotFoundError as exc:
        _raise_payment_error(exc)
    return [PaymentRead.model_validate(payment) for payment in payments]


@router.get(
    "/payments/{payment_id}",
    response_model=PaymentResultRead,
    dependencies=[payment_access],
)
async def get_payment(
    payment_id: int, session: Session = Depends(get_db)
) -> PaymentResultRead:
    try:
        operation = await PaymentService(session).get(payment_id)
    except NotFoundError as exc:
        _raise_payment_error(exc)
    return _result(operation)


@router.post(
    "/payments/{payment_id}/test-result",
    response_model=PaymentResultRead,
    dependencies=[payment_access],
)
async def process_test_payment_result(
    payment_id: int,
    data: TestPaymentResult,
    session: Session = Depends(get_db),
) -> PaymentResultRead:
    try:
        operation = await PaymentService(session).process_test_result(
            payment_id, data
        )
    except (
        NotFoundError,
        InvalidStateError,
        AlreadyExistsError,
        PriceChangedError,
    ) as exc:
        _raise_payment_error(exc)
    return _result(operation)


@router.post(
    "/payments/{payment_id}/expire",
    response_model=PaymentResultRead,
    dependencies=[payment_access],
)
async def expire_payment(
    payment_id: int, session: Session = Depends(get_db)
) -> PaymentResultRead:
    try:
        operation = await PaymentService(session).expire(payment_id)
    except (NotFoundError, InvalidStateError) as exc:
        _raise_payment_error(exc)
    return _result(operation)


@router.post(
    "/payments/{payment_id}/refunds",
    response_model=PaymentRefundResultRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[payment_access],
)
async def create_payment_refund(
    payment_id: int,
    data: PaymentRefundCreate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> PaymentRefundResultRead:
    try:
        operation = await PaymentService(session).create_refund(
            payment_id, data, getattr(user, "id", None)
        )
    except (
        NotFoundError,
        InvalidStateError,
        AlreadyExistsError,
    ) as exc:
        _raise_payment_error(exc)
    return _refund_result(operation)


@router.get(
    "/payments/{payment_id}/refunds",
    response_model=list[PaymentRefundRead],
    dependencies=[payment_access],
)
async def list_payment_refunds(
    payment_id: int, session: Session = Depends(get_db)
) -> list[PaymentRefundRead]:
    try:
        refunds = await PaymentService(session).refunds_for_payment(payment_id)
    except NotFoundError as exc:
        _raise_payment_error(exc)
    return [PaymentRefundRead.model_validate(refund) for refund in refunds]


@router.get(
    "/refunds/{refund_id}",
    response_model=PaymentRefundRead,
    dependencies=[payment_access],
)
async def get_refund(
    refund_id: int, session: Session = Depends(get_db)
) -> PaymentRefundRead:
    try:
        refund = await PaymentService(session).get_refund(refund_id)
    except NotFoundError as exc:
        _raise_payment_error(exc)
    return PaymentRefundRead.model_validate(refund)


@router.post(
    "/refunds/{refund_id}/decision",
    response_model=PaymentRefundResultRead,
    dependencies=[payment_access],
)
async def decide_refund(
    refund_id: int,
    data: PaymentRefundDecisionRequest,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> PaymentRefundResultRead:
    try:
        operation = await PaymentService(session).decide_refund(
            refund_id, data, getattr(user, "id", None)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_payment_error(exc)
    return _refund_result(operation)


@router.post(
    "/refunds/{refund_id}/record",
    response_model=PaymentRefundResultRead,
    dependencies=[payment_access],
)
async def record_refund(
    refund_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> PaymentRefundResultRead:
    try:
        operation = await PaymentService(session).record_refund(
            refund_id, getattr(user, "id", None)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_payment_error(exc)
    return _refund_result(operation)
