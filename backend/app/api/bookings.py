from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import (
    AlreadyExistsError,
    InvalidStateError,
    NotFoundError,
    PriceChangedError,
)
from app.models.user_model import User
from app.schemas.booking_schema import (
    BookingCancel,
    BookingCreate,
    BookingHotelCreate,
    BookingItemRead,
    BookingRead,
    BookingResume,
    BookingStatus,
    BookingStatusHistoryRead,
    BookingSuspend,
    BookingTravelerCreate,
    BookingUpdate,
)
from app.schemas.flight_schema import ManualFlightCreate
from app.schemas.payment_schema import BookingCancellationRead
from app.services.booking_service import BookingService
from app.services.document_service import DocumentService


router = APIRouter(prefix="/bookings", tags=["Bookings"])
booking_access = Depends(require_role("admin", "manager"))


def _actor_id(user: User) -> int | None:
    return getattr(user, "id", None)


def _raise_booking_error(exc: Exception) -> None:
    if isinstance(exc, NotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    if isinstance(exc, (InvalidStateError, AlreadyExistsError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    raise exc


@router.get("", response_model=list[BookingRead], dependencies=[booking_access])
async def list_bookings(
    booking_status: BookingStatus | None = Query(default=None, alias="status"),
    organizer_client_id: int | None = Query(default=None, gt=0),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db),
) -> list[BookingRead]:
    bookings = await BookingService(session).list(
        status=booking_status.value if booking_status else None,
        organizer_client_id=organizer_client_id,
        skip=offset,
        limit=limit,
    )
    return [BookingRead.model_validate(booking) for booking in bookings]


@router.post(
    "",
    response_model=BookingRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[booking_access],
)
async def create_booking(
    data: BookingCreate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).create(data, _actor_id(user))
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.get(
    "/{booking_id}",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def get_booking(
    booking_id: int, session: Session = Depends(get_db)
) -> BookingRead:
    try:
        booking = await BookingService(session).get(booking_id)
    except NotFoundError as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.get(
    "/{booking_id}/documents/hotel-vouchers/{item_id}",
    dependencies=[booking_access],
)
async def download_hotel_voucher(
    booking_id: int, item_id: int, session: Session = Depends(get_db)
) -> Response:
    try:
        document = await DocumentService(session).hotel_voucher(booking_id, item_id)
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return Response(
        content=document,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="voucher_booking{booking_id}_hotel{item_id}.pdf"'
            )
        },
    )


@router.get(
    "/{booking_id}/documents/tickets/{traveler_id}",
    dependencies=[booking_access],
)
async def download_traveler_tickets(
    booking_id: int, traveler_id: int, session: Session = Depends(get_db)
) -> Response:
    try:
        document = await DocumentService(session).traveler_tickets(
            booking_id, traveler_id
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return Response(
        content=document,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="tickets_booking{booking_id}_traveler{traveler_id}.pdf"'
            )
        },
    )


@router.put(
    "/{booking_id}",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def update_booking(
    booking_id: int,
    data: BookingUpdate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).update(
            booking_id, data, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.post(
    "/{booking_id}/travelers",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def add_booking_traveler(
    booking_id: int,
    data: BookingTravelerCreate,
    session: Session = Depends(get_db),
) -> BookingRead:
    try:
        booking = await BookingService(session).add_traveler(booking_id, data.client_id)
    except (NotFoundError, AlreadyExistsError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.delete(
    "/{booking_id}/travelers/{client_id}",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def remove_booking_traveler(
    booking_id: int,
    client_id: int,
    session: Session = Depends(get_db),
) -> BookingRead:
    try:
        booking = await BookingService(session).remove_traveler(booking_id, client_id)
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.post(
    "/{booking_id}/hotels",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def add_booking_hotel(
    booking_id: int,
    data: BookingHotelCreate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).add_hotel(
            booking_id, data, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.delete(
    "/{booking_id}/hotels/{item_id}",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def remove_booking_hotel(
    booking_id: int,
    item_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).remove_hotel(
            booking_id, item_id, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.post(
    "/{booking_id}/flights/manual",
    response_model=BookingRead,
    dependencies=[booking_access],
    responses={
        403: {"description": "Manual flight entry is disabled"},
        404: {"description": "Booking or traveler was not found"},
        409: {"description": "Booking cannot accept this flight"},
        422: {"description": "Invalid manual flight data"},
    },
)
async def add_manual_booking_flight(
    booking_id: int,
    data: ManualFlightCreate,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).add_manual_flight(
            booking_id, data, _actor_id(user)
        )
    except (NotFoundError, AlreadyExistsError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.get(
    "/{booking_id}/flights",
    response_model=list[BookingItemRead],
    dependencies=[booking_access],
)
async def list_booking_flights(
    booking_id: int, session: Session = Depends(get_db)
) -> list[BookingItemRead]:
    try:
        items = await BookingService(session).flights(booking_id)
    except NotFoundError as exc:
        _raise_booking_error(exc)
    return [BookingItemRead.model_validate(item) for item in items]


@router.delete(
    "/{booking_id}/flights/{item_id}",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def remove_booking_flight(
    booking_id: int,
    item_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).remove_flight(
            booking_id, item_id, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.get(
    "/{booking_id}/history",
    response_model=list[BookingStatusHistoryRead],
    dependencies=[booking_access],
)
async def booking_history(
    booking_id: int, session: Session = Depends(get_db)
) -> list[BookingStatusHistoryRead]:
    try:
        history = await BookingService(session).history(booking_id)
    except NotFoundError as exc:
        _raise_booking_error(exc)
    return [BookingStatusHistoryRead.model_validate(entry) for entry in history]


@router.post(
    "/{booking_id}/suspend",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def suspend_booking(
    booking_id: int,
    data: BookingSuspend,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).suspend(
            booking_id, data.reason, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.post(
    "/{booking_id}/resume",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def resume_booking(
    booking_id: int,
    data: BookingResume,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).resume(
            booking_id, data, _actor_id(user)
        )
    except PriceChangedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": str(exc),
                "price_changed": True,
                "requires_confirmation": True,
                "previous_total_price": format(exc.previous_price, ".2f"),
                "current_total_price": format(exc.current_price, ".2f"),
            },
        ) from exc
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def cancel_booking(
    booking_id: int,
    data: BookingCancel | None = None,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).cancel(
            booking_id, data.reason if data else None, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.post(
    "/{booking_id}/complete",
    response_model=BookingRead,
    dependencies=[booking_access],
)
async def complete_booking(
    booking_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(require_role("admin", "manager")),
) -> BookingRead:
    try:
        booking = await BookingService(session).complete(
            booking_id, _actor_id(user)
        )
    except (NotFoundError, InvalidStateError) as exc:
        _raise_booking_error(exc)
    return BookingRead.model_validate(booking)


@router.get(
    "/{booking_id}/cancellation",
    response_model=BookingCancellationRead,
    dependencies=[booking_access],
)
async def get_booking_cancellation(
    booking_id: int, session: Session = Depends(get_db)
) -> BookingCancellationRead:
    try:
        cancellation = await BookingService(session).cancellation(booking_id)
    except NotFoundError as exc:
        _raise_booking_error(exc)
    return BookingCancellationRead.model_validate(cancellation)
