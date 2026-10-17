from datetime import date, datetime, timezone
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
from app.models.booking_model import (
    Booking,
    BookingItem,
    BookingStatusHistory,
    BookingTraveler,
)
from app.models.client_model import Client
from app.models.hotel_model import Hotel
from app.models.tour_model import Tour
from app.repositories.booking_repository import BookingRepository
from app.repositories.tour_repository import TourRepository
from app.schemas.booking_schema import (
    BookingCancel,
    BookingCreate,
    BookingHotelCreate,
    BookingResume,
    BookingStep,
    BookingUpdate,
)


MONEY_QUANTUM = Decimal("0.01")
MAX_PRICE = Decimal("9999999999.99")
BOOKING_STEPS = tuple(step.value for step in BookingStep)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class BookingService:
    def __init__(self, session: Session) -> None:
        self.repository = BookingRepository(session)
        self.session = session

    async def list(
        self,
        *,
        status: str | None = None,
        organizer_client_id: int | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Booking]:
        return await run_in_threadpool(
            self.repository.list,
            status=status,
            organizer_client_id=organizer_client_id,
            skip=skip,
            limit=limit,
        )

    async def get(self, booking_id: int) -> Booking:
        return await run_in_threadpool(self._get_sync, booking_id)

    def _get_sync(self, booking_id: int) -> Booking:
        booking = self.repository.get(booking_id)
        if booking is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        return booking

    async def create(
        self, data: BookingCreate, actor_user_id: int | None
    ) -> Booking:
        return await run_in_threadpool(self._create_sync, data, actor_user_id)

    def _create_sync(
        self, data: BookingCreate, actor_user_id: int | None
    ) -> Booking:
        try:
            if self.session.get(Client, data.organizer_client_id) is None:
                raise NotFoundError(
                    f"Organizer client with id {data.organizer_client_id} was not found"
                )
            tour = self._active_tour(data.tour_id)
            self._validate_tour_owner(tour, data.organizer_client_id)
            booking = Booking(
                organizer_client_id=data.organizer_client_id,
                tour_id=tour.id,
                status="draft",
                current_step=BookingStep.TOUR.value,
                total_price=Decimal("0.00"),
                departure_date=data.departure_date,
                return_date=data.return_date,
            )
            self.repository.create(booking)
            self.session.flush()

            for client_id in data.traveler_ids:
                self._require_client(client_id)
                booking.travelers.append(BookingTraveler(client_id=client_id))

            self.session.flush()
            self._validate_hot_tour_capacity(tour, len(booking.travelers))
            self._recalculate_total(booking, tour)
            self._record_status(booking, None, "draft", actor_user_id, "Created")
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    async def update(
        self,
        booking_id: int,
        data: BookingUpdate,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._update_sync, booking_id, data, actor_user_id
        )

    def _update_sync(
        self,
        booking_id: int,
        data: BookingUpdate,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_editable_draft(booking_id)
            values = data.model_dump(exclude_unset=True)
            new_departure = values.get("departure_date", booking.departure_date)
            new_return = values.get("return_date", booking.return_date)
            self._validate_dates(new_departure, new_return)
            self._validate_existing_stays_in_dates(
                booking, new_departure, new_return
            )

            if "tour_id" in values:
                tour = self._active_tour(values["tour_id"])
                self._validate_tour_owner(tour, booking.organizer_client_id)
                booking.tour_id = tour.id
            else:
                tour = self._active_tour(booking.tour_id)

            if "current_step" in values:
                next_step = values["current_step"].value
                self._validate_step_transition(booking.current_step, next_step)
                booking.current_step = next_step
            if "departure_date" in values:
                booking.departure_date = values["departure_date"]
            if "return_date" in values:
                booking.return_date = values["return_date"]

            self._recalculate_total(booking, tour)
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    async def add_traveler(self, booking_id: int, client_id: int) -> Booking:
        return await run_in_threadpool(
            self._add_traveler_sync, booking_id, client_id
        )

    def _add_traveler_sync(self, booking_id: int, client_id: int) -> Booking:
        try:
            booking = self._require_editable_draft(booking_id)
            self._require_client(client_id)
            if self.repository.get_traveler(booking_id, client_id) is not None:
                raise AlreadyExistsError(
                    "This client is already a traveler on the booking"
                )
            if len(booking.travelers) >= 100:
                raise InvalidStateError("A booking cannot contain more than 100 travelers")
            tour = self._active_tour(booking.tour_id)
            self._validate_hot_tour_capacity(tour, len(booking.travelers) + 1)
            if booking.current_step == "tour":
                booking.current_step = "travelers"
            booking.travelers.append(BookingTraveler(client_id=client_id))
            self._recalculate_total(booking, tour)
            self.session.commit()
            return self._get_sync(booking.id)
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError(
                "This client is already a traveler on the booking"
            ) from exc
        except Exception:
            self.session.rollback()
            raise

    async def remove_traveler(self, booking_id: int, client_id: int) -> Booking:
        return await run_in_threadpool(
            self._remove_traveler_sync, booking_id, client_id
        )

    def _remove_traveler_sync(self, booking_id: int, client_id: int) -> Booking:
        try:
            booking = self._require_editable_draft(booking_id)
            traveler = self.repository.get_traveler(booking_id, client_id)
            if traveler is None:
                raise NotFoundError(
                    f"Client {client_id} is not a traveler on booking {booking_id}"
                )
            booking.travelers.remove(traveler)
            self.session.flush()
            self._recalculate_total(booking, self._active_tour(booking.tour_id))
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    async def history(self, booking_id: int) -> list[BookingStatusHistory]:
        return await run_in_threadpool(self._history_sync, booking_id)

    def _history_sync(self, booking_id: int) -> list[BookingStatusHistory]:
        self._require_booking(booking_id, lock=False)
        return self.repository.get_history(booking_id)

    async def add_hotel(
        self,
        booking_id: int,
        data: BookingHotelCreate,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._add_hotel_sync, booking_id, data, actor_user_id
        )

    def _add_hotel_sync(
        self,
        booking_id: int,
        data: BookingHotelCreate,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_editable_draft(booking_id)
            hotel = self.session.get(Hotel, data.hotel_id)
            if hotel is None:
                raise NotFoundError(f"Hotel with id {data.hotel_id} was not found")
            if not hotel.is_active:
                raise InvalidStateError(f"Hotel with id {data.hotel_id} is not active")
            self._validate_stay_in_booking_dates(booking, data)
            for item in booking.items:
                if (
                    item.item_type == "hotel"
                    and item.check_in is not None
                    and item.check_out is not None
                    and data.check_in < item.check_out
                    and data.check_out > item.check_in
                ):
                    raise InvalidStateError(
                        f"Hotel stay overlaps booking item {item.id}"
                    )

            nights = (data.check_out - data.check_in).days
            quantity = nights * data.rooms
            line_total = (hotel.price_per_night * quantity).quantize(
                MONEY_QUANTUM, rounding=ROUND_HALF_UP
            )
            item = BookingItem(
                booking_id=booking.id,
                item_type="hotel",
                description=f"{hotel.name}, {hotel.city}",
                reference_id=hotel.id,
                quantity=quantity,
                unit_price=hotel.price_per_night,
                line_total=line_total,
                currency=booking.currency,
                hotel_id=hotel.id,
                check_in=data.check_in,
                check_out=data.check_out,
                rooms=data.rooms,
            )
            booking.items.append(item)
            self.session.flush()
            self._recalculate_total(booking, self._active_tour(booking.tour_id))
            self._record_status(
                booking,
                booking.status,
                booking.status,
                actor_user_id,
                (
                    f"Hotel added: item_id={item.id}, hotel_id={hotel.id}, "
                    f"check_in={data.check_in}, check_out={data.check_out}, "
                    f"rooms={data.rooms}"
                ),
            )
            self.session.commit()
            return self._get_sync(booking_id)
        except Exception:
            self.session.rollback()
            raise

    async def remove_hotel(
        self,
        booking_id: int,
        item_id: int,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._remove_hotel_sync, booking_id, item_id, actor_user_id
        )

    def _remove_hotel_sync(
        self,
        booking_id: int,
        item_id: int,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_editable_draft(booking_id)
            item = next(
                (
                    candidate
                    for candidate in booking.items
                    if candidate.id == item_id
                    and candidate.item_type == "hotel"
                ),
                None,
            )
            if item is None:
                raise NotFoundError(
                    f"Hotel item with id {item_id} was not found in booking {booking_id}"
                )
            event_description = (
                f"Hotel removed: item_id={item.id}, hotel_id={item.hotel_id}, "
                f"check_in={item.check_in}, check_out={item.check_out}, rooms={item.rooms}"
            )
            booking.items.remove(item)
            self.session.flush()
            self._recalculate_total(booking, self._active_tour(booking.tour_id))
            self._record_status(
                booking,
                booking.status,
                booking.status,
                actor_user_id,
                event_description,
            )
            self.session.commit()
            return self._get_sync(booking_id)
        except Exception:
            self.session.rollback()
            raise

    async def suspend(
        self,
        booking_id: int,
        reason: str,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._suspend_sync, booking_id, reason, actor_user_id
        )

    def _suspend_sync(
        self,
        booking_id: int,
        reason: str,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_booking(booking_id)
            if booking.status != "draft":
                raise InvalidStateError(
                    f"Cannot suspend a booking in status '{booking.status}'"
                )
            if not booking.travelers:
                raise InvalidStateError(
                    "At least one traveler is required before suspending a booking"
                )
            old_status = booking.status
            booking.suspended_from_status = old_status
            booking.status = "visa_pending"
            booking.suspended_at = utcnow_naive()
            booking.suspension_reason = reason.strip()
            self._record_status(
                booking, old_status, "visa_pending", actor_user_id, reason.strip()
            )
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    async def resume(
        self,
        booking_id: int,
        data: BookingResume,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._resume_sync, booking_id, data, actor_user_id
        )

    def _resume_sync(
        self,
        booking_id: int,
        data: BookingResume,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_booking(booking_id)
            if booking.status != "visa_pending" or booking.suspended_at is None:
                raise InvalidStateError("Only a suspended booking can be resumed")
            if not booking.travelers:
                raise InvalidStateError(
                    "At least one traveler is required before resuming a booking"
                )
            tour = self._active_tour(booking.tour_id)
            self._validate_booking_dates_for_resume(booking)
            current_price = self._calculate_total_with_tour_price(booking, tour)
            if current_price != booking.total_price:
                if data.expected_total_price != current_price:
                    raise PriceChangedError(booking.total_price, current_price)
                self._recalculate_total(booking, tour)

            if not self._visa_clearance_satisfied(booking):
                raise InvalidStateError(
                    "Visa review is not complete; the booking cannot be resumed yet"
                )

            old_status = booking.status
            restored_status = booking.suspended_from_status or "draft"
            if restored_status not in {"draft", "awaiting_payment"}:
                raise InvalidStateError("The saved booking status cannot be resumed")
            booking.status = restored_status
            booking.suspended_from_status = None
            booking.resumed_at = utcnow_naive()
            booking.resume_count += 1
            self._record_status(
                booking,
                old_status,
                restored_status,
                actor_user_id,
                "Booking resumed",
            )
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    async def cancel(
        self,
        booking_id: int,
        reason: str | None,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._cancel_sync, booking_id, reason, actor_user_id
        )

    def _cancel_sync(
        self,
        booking_id: int,
        reason: str | None,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_booking(booking_id)
            if booking.status not in {"draft", "visa_pending", "awaiting_payment"}:
                raise InvalidStateError(
                    f"Cannot cancel a booking in status '{booking.status}'"
                )
            old_status = booking.status
            booking.status = "cancelled"
            booking.suspended_from_status = None
            self._record_status(
                booking, old_status, "cancelled", actor_user_id, reason
            )
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    def _require_booking(self, booking_id: int, *, lock: bool = True) -> Booking:
        booking = (
            self.repository.get_for_update(booking_id)
            if lock
            else self.repository.get(booking_id)
        )
        if booking is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        return booking

    def _require_editable_draft(self, booking_id: int) -> Booking:
        booking = self._require_booking(booking_id)
        if booking.status != "draft":
            raise InvalidStateError(
                f"Only draft bookings can be edited (current status: {booking.status})"
            )
        return booking

    def _require_client(self, client_id: int) -> Client:
        client = self.session.get(Client, client_id)
        if client is None:
            raise NotFoundError(f"Client with id {client_id} was not found")
        return client

    def _active_tour(self, tour_id: int) -> Tour:
        tour = self.session.get(Tour, tour_id)
        if tour is None:
            raise NotFoundError(f"Tour with id {tour_id} was not found")
        if not tour.is_active:
            raise InvalidStateError(f"Tour with id {tour_id} is not available")
        if tour.type == "hot" and tour.hot_until < date.today():
            raise InvalidStateError(f"Hot tour with id {tour_id} has expired")
        return tour

    def _validate_tour_owner(self, tour: Tour, organizer_client_id: int) -> None:
        if tour.type == "custom" and tour.client_id != organizer_client_id:
            raise InvalidStateError(
                "Only the owner of a custom tour can organize its booking"
            )

    def _validate_hot_tour_capacity(self, tour: Tour, traveler_count: int) -> None:
        if tour.type != "hot":
            return
        seats_available = TourRepository(self.session).seats_available(tour)
        if seats_available is not None and traveler_count > seats_available:
            raise InvalidStateError(
                f"Only {seats_available} seats are currently available"
            )

    def _recalculate_total(self, booking: Booking, tour: Tour) -> None:
        traveler_count = len(booking.travelers)
        tour_item = next(
            (item for item in booking.items if item.item_type == "tour"), None
        )
        if traveler_count == 0 and tour_item is not None:
            booking.items.remove(tour_item)
        elif traveler_count > 0:
            tour_total = self._calculate_price(tour, traveler_count)
            if tour_item is None:
                booking.items.append(
                    BookingItem(
                        item_type="tour",
                        description=tour.name,
                        reference_id=tour.id,
                        quantity=traveler_count,
                        unit_price=tour.base_price,
                        line_total=tour_total,
                        currency=booking.currency,
                    )
                )
            else:
                tour_item.description = tour.name
                tour_item.reference_id = tour.id
                tour_item.quantity = traveler_count
                tour_item.unit_price = tour.base_price
                tour_item.line_total = tour_total
                tour_item.hotel_id = None
                tour_item.check_in = None
                tour_item.check_out = None
                tour_item.rooms = None
        self.session.flush()
        active_items = self.repository.get_items(booking.id)
        booking.total_price = sum(
            (item.line_total for item in active_items), start=Decimal("0.00")
        ).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        if booking.total_price > MAX_PRICE:
            raise InvalidStateError("The calculated booking price exceeds the limit")
        self.session.flush()

    @staticmethod
    def _validate_stay_in_booking_dates(
        booking: Booking, data: BookingHotelCreate
    ) -> None:
        if booking.departure_date is None or booking.return_date is None:
            raise InvalidStateError(
                "Tour departure_date and return_date are required before selecting hotels"
            )
        if data.check_in < booking.departure_date or data.check_out > booking.return_date:
            raise InvalidStateError(
                "Hotel stay dates must be within the booking tour dates"
            )

    @staticmethod
    def _validate_existing_stays_in_dates(
        booking: Booking,
        departure_date: date | None,
        return_date: date | None,
    ) -> None:
        for item in booking.items:
            if item.item_type != "hotel":
                continue
            if (
                departure_date is None
                or return_date is None
                or item.check_in is None
                or item.check_out is None
                or item.check_in < departure_date
                or item.check_out > return_date
            ):
                raise InvalidStateError(
                    "Booking dates cannot exclude an existing hotel stay"
                )

    @staticmethod
    def _calculate_price(tour: Tour, traveler_count: int) -> Decimal:
        amount = (tour.base_price * traveler_count).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        if amount > MAX_PRICE:
            raise InvalidStateError("The calculated booking price exceeds the limit")
        return amount

    def _calculate_total_with_tour_price(
        self, booking: Booking, tour: Tour
    ) -> Decimal:
        tour_total = self._calculate_price(tour, len(booking.travelers))
        hotel_total = sum(
            (
                item.line_total
                for item in booking.items
                if item.item_type == "hotel"
            ),
            start=Decimal("0.00"),
        )
        amount = (tour_total + hotel_total).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        if amount > MAX_PRICE:
            raise InvalidStateError("The calculated booking price exceeds the limit")
        return amount

    @staticmethod
    def _validate_dates(departure_date: date | None, return_date: date | None) -> None:
        if departure_date and return_date and return_date < departure_date:
            raise InvalidStateError("Return date cannot be before departure date")

    @staticmethod
    def _validate_step_transition(current_step: str, next_step: str) -> None:
        current_index = BOOKING_STEPS.index(current_step)
        next_index = BOOKING_STEPS.index(next_step)
        if abs(next_index - current_index) > 1:
            raise InvalidStateError(
                f"Cannot move from booking step '{current_step}' to '{next_step}'"
            )

    def _validate_booking_dates_for_resume(self, booking: Booking) -> None:
        self._validate_dates(booking.departure_date, booking.return_date)
        if booking.departure_date and booking.departure_date < date.today():
            raise InvalidStateError("The booking departure date has passed")

    @staticmethod
    def _visa_clearance_satisfied(booking: Booking) -> bool:
        """Remain closed until a trusted visa-case integration is available."""
        return False

    def _record_status(
        self,
        booking: Booking,
        old_status: str | None,
        new_status: str,
        actor_user_id: int | None,
        reason: str | None,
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
