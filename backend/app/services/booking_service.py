from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import (
    AlreadyExistsError,
    InvalidStateError,
    NotFoundError,
    PriceChangedError,
)
from app.core.settings import MAX_FLIGHTS_PER_BOOKING, settings
from app.models.booking_model import (
    Booking,
    BookingItem,
    BookingStatusHistory,
    BookingTraveler,
)
from app.models.client_model import Client
from app.models.hotel_model import Hotel
from app.models.payment_model import BookingCancellation, CancellationRule
from app.models.tour_model import Tour
from app.models.visa_model import VisaCase
from app.repositories.booking_repository import BookingRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.tour_repository import TourRepository
from app.schemas.booking_schema import (
    BookingCancel,
    BookingCreate,
    BookingFlightCreate,
    BookingHotelCreate,
    BookingResume,
    BookingStep,
    BookingUpdate,
)
from app.schemas.flight_schema import (
    FlightItinerary,
    FlightOffer,
    FlightSegment,
    ManualFlightCreate,
)


MONEY_QUANTUM = Decimal("0.01")
MAX_PRICE = Decimal("9999999999.99")
BOOKING_STEPS = tuple(step.value for step in BookingStep)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class BookingService:
    def __init__(self, session: Session) -> None:
        self.repository = BookingRepository(session)
        self.payment_repository = PaymentRepository(session)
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
            if {"tour_id", "departure_date", "return_date"}.intersection(values) and self._has_flights(booking):
                raise InvalidStateError(
                    "Remove selected flight offers before changing the tour or travel dates"
                )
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
                if next_step == BookingStep.PAYMENT.value:
                    if self._has_unverified_flights(booking):
                        raise InvalidStateError(
                            "Flight prices are unverified; payment requires a verified offer "
                            "or FLIGHTS_TEST_PAYMENT_ENABLED=true"
                        )
                    if not self._payment_visa_clearance_satisfied(booking):
                        raise InvalidStateError(
                            "A required visa case must be approved before payment"
                        )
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
            if self._has_flights(booking):
                raise InvalidStateError(
                    "Remove selected flight offers before changing the traveler list"
                )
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
            if self._has_flights(booking):
                raise InvalidStateError(
                    "Remove selected flight offers before changing the traveler list"
                )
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

    async def add_flight(
        self,
        booking_id: int,
        offer: FlightOffer,
        data: BookingFlightCreate,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._add_flight_sync,
            booking_id,
            offer,
            data,
            actor_user_id,
        )

    def _add_flight_sync(
        self,
        booking_id: int,
        offer: FlightOffer,
        data: BookingFlightCreate,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_booking(booking_id)
            traveler = self._require_booking_traveler(
                booking_id, data.traveler_id
            )
            itinerary = (
                offer.itineraries[0] if offer.itineraries else FlightItinerary()
            )
            offer = offer.model_copy(
                update={
                    "itineraries": [
                        itinerary.model_copy(
                            update={
                                "departure_date": data.departure_at.date(),
                                "departure_at": data.departure_at,
                                "arrival_at": data.arrival_at,
                            }
                        )
                    ],
                    "passenger_count": 1,
                }
            )
            self._attach_flight(
                booking,
                traveler,
                offer,
                data.departure_at,
                data.arrival_at,
                actor_user_id,
            )
            self.session.commit()
            return self._get_sync(booking_id)
        except Exception:
            self.session.rollback()
            raise

    async def add_manual_flight(
        self,
        booking_id: int,
        data: ManualFlightCreate,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._add_manual_flight_sync, booking_id, data, actor_user_id
        )

    def _add_manual_flight_sync(
        self,
        booking_id: int,
        data: ManualFlightCreate,
        actor_user_id: int | None,
    ) -> Booking:
        try:
            booking = self._require_booking(booking_id)
            traveler = self._require_booking_traveler(
                booking_id, data.traveler_id
            )
            segments = [
                FlightSegment(
                    origin=segment.origin,
                    destination=segment.destination,
                    departure_at=segment.departure_at,
                    arrival_at=segment.arrival_at,
                    carrier=segment.carrier,
                    flight_number=segment.flight_number,
                    cabin_class=data.cabin_class,
                )
                for segment in data.segments
            ]
            first_segment = data.segments[0]
            last_segment = data.segments[-1]
            offer = FlightOffer(
                provider="manual",
                offer_id=str(uuid4()),
                itineraries=[
                    FlightItinerary(
                        origin=first_segment.origin,
                        destination=last_segment.destination,
                        departure_date=first_segment.departure_at.date(),
                        departure_at=first_segment.departure_at,
                        arrival_at=last_segment.arrival_at,
                        stops=len(segments) - 1,
                        segments=segments,
                    )
                ],
                carrier=first_segment.carrier,
                flight_numbers=[
                    segment.flight_number
                    for segment in data.segments
                    if segment.flight_number
                ],
                cabin_class=data.cabin_class,
                currency=data.currency,
                total_price=data.price,
                price_per_passenger=data.price,
                passenger_count=1,
                received_at=datetime.now(timezone.utc),
                is_cached=False,
                price_check_status="unsupported",
            )
            self._attach_flight(
                booking,
                traveler,
                offer,
                first_segment.departure_at,
                last_segment.arrival_at,
                actor_user_id,
            )
            self.session.commit()
            return self._get_sync(booking_id)
        except Exception:
            self.session.rollback()
            raise

    def _attach_flight(
        self,
        booking: Booking,
        traveler: BookingTraveler,
        offer: FlightOffer,
        departure_at: datetime,
        arrival_at: datetime,
        actor_user_id: int | None,
    ) -> None:
        if booking.status != "draft":
            raise InvalidStateError(
                f"Only draft bookings can be edited (current status: {booking.status})"
            )
        if arrival_at <= departure_at:
            raise InvalidStateError("arrival_at must be later than departure_at")
        if offer.total_price <= 0:
            raise InvalidStateError("The selected flight price must be positive")
        if offer.currency != booking.currency:
            raise InvalidStateError(
                f"Flight currency {offer.currency} does not match booking currency "
                f"{booking.currency}; currency conversion is not supported"
            )
        if (
            len(offer.currency) != 3
            or not offer.currency.isascii()
            or not offer.currency.isalpha()
            or not offer.currency.isupper()
        ):
            raise InvalidStateError("The selected flight currency is invalid")
        active_flight_count = sum(
            item.item_type == "flight" for item in booking.items
        )
        if active_flight_count >= MAX_FLIGHTS_PER_BOOKING:
            raise InvalidStateError(
                f"В бронировании может быть не более {MAX_FLIGHTS_PER_BOOKING} перелётов"
            )
        for item in booking.items:
            if item.item_type != "flight" or item.traveler_id != traveler.id:
                continue
            saved_offer = FlightOffer.model_validate_json(item.flight_snapshot or "")
            if saved_offer.offer_id == offer.offer_id:
                raise AlreadyExistsError(
                    "This flight offer is already selected for the traveler"
                )

        expires_at = offer.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if offer.price_check_status == "expired" or (
            expires_at is not None and expires_at <= datetime.now(timezone.utc)
        ):
            raise InvalidStateError(
                "The selected flight offer has expired; search again"
            )
        snapshot = json.dumps(
            offer.model_dump(mode="json", exclude={"selection_token"}),
            separators=(",", ":"),
            sort_keys=True,
        )
        item = BookingItem(
            booking_id=booking.id,
            traveler_id=traveler.id,
            item_type="flight",
            description=self._flight_description(offer),
            reference_id=None,
            quantity=1,
            unit_price=offer.total_price,
            line_total=offer.total_price,
            currency=offer.currency,
            flight_snapshot=snapshot,
        )
        booking.items.append(item)
        self.session.flush()
        self._recalculate_total(booking, self._active_tour(booking.tour_id))
        event = (
            f"Flight added: item_id={item.id}, traveler_id={traveler.id}, "
            f"provider={offer.provider}, offer_id={offer.offer_id}, "
            f"price={offer.total_price} {offer.currency}"
        )
        self._record_status(
            booking, booking.status, booking.status, actor_user_id, event
        )

    async def remove_flight(
        self,
        booking_id: int,
        item_id: int,
        actor_user_id: int | None,
    ) -> Booking:
        return await run_in_threadpool(
            self._remove_flight_sync, booking_id, item_id, actor_user_id
        )

    def _remove_flight_sync(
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
                    if candidate.id == item_id and candidate.item_type == "flight"
                ),
                None,
            )
            if item is None:
                raise NotFoundError(
                    f"Flight item with id {item_id} was not found in booking {booking_id}"
                )
            offer = FlightOffer.model_validate_json(item.flight_snapshot or "")
            event = (
                f"Flight removed: item_id={item.id}, provider={offer.provider}, "
                f"offer_id={offer.offer_id}, price={item.line_total} {item.currency}"
            )
            booking.items.remove(item)
            self.session.flush()
            self._recalculate_total(booking, self._active_tour(booking.tour_id))
            self._record_status(
                booking, booking.status, booking.status, actor_user_id, event
            )
            self.session.commit()
            return self._get_sync(booking_id)
        except Exception:
            self.session.rollback()
            raise

    async def flights(self, booking_id: int) -> list[BookingItem]:
        return await run_in_threadpool(self._flights_sync, booking_id)

    def _flights_sync(self, booking_id: int) -> list[BookingItem]:
        self._require_booking(booking_id, lock=False)
        return [
            item
            for item in self.repository.get_items(booking_id)
            if item.item_type == "flight"
        ]

    @staticmethod
    def _flight_description(offer: FlightOffer) -> str:
        itinerary = offer.itineraries[0] if offer.itineraries else None
        route = (
            f"{itinerary.origin or '?'}-{itinerary.destination or '?'}"
            if itinerary is not None
            else "route unavailable"
        )
        return f"{offer.carrier or offer.provider}: {route}"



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
                    "Visa review is not complete: requirement decisions or approvals "
                    "are incomplete; "
                    "the booking cannot be resumed yet"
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
            existing = self.payment_repository.get_cancellation(booking_id)
            if booking.status == "cancelled":
                if existing is not None:
                    return booking
                raise InvalidStateError(
                    "The booking was cancelled without a cancellation record"
                )
            if booking.status not in {
                "draft",
                "visa_pending",
                "awaiting_payment",
                "confirmed",
            }:
                raise InvalidStateError(
                    f"Cannot cancel a booking in status '{booking.status}'"
                )
            if existing is not None:
                raise InvalidStateError(
                    "A cancellation record already exists for this booking"
                )

            payments = self.payment_repository.list_for_booking_for_update(
                booking_id
            )
            refunds = self.payment_repository.list_refunds_for_booking(
                booking_id, for_update=True
            )
            if any(
                refund.status in {"pending", "approved", "recorded"}
                for refund in refunds
            ):
                raise InvalidStateError(
                    "An active refund operation conflicts with cancellation"
                )
            for payment in payments:
                if payment.status == "pending":
                    raise InvalidStateError(
                        "A payment attempt is still pending; resolve it before cancelling"
                    )
                if payment.requires_manual_review:
                    raise InvalidStateError(
                        "A payment requires manual review; resolve it before cancelling"
                    )
                if payment.status in {
                    "refund_pending",
                    "refunded",
                    "partially_refunded",
                }:
                    raise InvalidStateError(
                        "A refund operation already exists; resolve it before cancelling"
                    )
                if payment.status == "succeeded" and booking.status != "confirmed":
                    raise InvalidStateError(
                        "A successful payment conflicts with the booking status; "
                        "manual review is required"
                    )
            has_successful_payment = any(
                payment.status == "succeeded" for payment in payments
            )
            applicable_rule = self._cancellation_rule_for(booking)
            if applicable_rule is not None and not applicable_rule.is_cancellation_allowed:
                raise InvalidStateError(
                    "The applicable cancellation rule does not permit cancellation"
                )
            if (
                applicable_rule is not None
                and applicable_rule.fixed_retention_amount is not None
                and applicable_rule.fixed_currency != booking.currency
            ):
                raise InvalidStateError(
                    "Cancellation retention currency does not match the booking"
                )
            successful_payments = [
                payment for payment in payments if payment.status == "succeeded"
            ]
            if successful_payments and any(
                payment.currency != booking.currency
                for payment in successful_payments
            ):
                raise InvalidStateError(
                    "Successful payment currency does not match the booking"
                )
            if (
                successful_payments
                and applicable_rule is not None
                and applicable_rule.fixed_retention_amount is not None
                and applicable_rule.fixed_retention_amount
                > sum(
                    (payment.amount for payment in successful_payments),
                    Decimal("0.00"),
                )
            ):
                raise InvalidStateError(
                    "Cancellation retention exceeds the successful payment total"
                )
            old_status = booking.status
            booking.status = "cancelled"
            booking.suspended_from_status = None
            cancellation = BookingCancellation(
                booking_id=booking.id,
                original_status=old_status,
                reason=reason,
                requested_by_user_id=actor_user_id,
                cancellation_rule_id=(
                    applicable_rule.id if applicable_rule is not None else None
                ),
                refund_requires_manual_review=(
                    has_successful_payment and applicable_rule is None
                ),
            )
            self.session.add(cancellation)
            self.session.flush()
            self._record_status(
                booking,
                old_status,
                "cancelled",
                actor_user_id,
                f"Cancellation {cancellation.id} recorded. {reason or ''}".strip(),
            )
            self.session.commit()
            return self._get_sync(booking.id)
        except Exception:
            self.session.rollback()
            raise

    def _cancellation_rule_for(self, booking: Booking) -> CancellationRule | None:
        today = date.today()
        days_before_departure = (
            (booking.departure_date - today).days
            if booking.departure_date is not None
            else None
        )
        applicable = []
        for rule in self.payment_repository.get_applicable_rules(
            booking.id, booking.tour_id
        ):
            if rule.valid_from is not None and rule.valid_from > today:
                continue
            if rule.valid_until is not None and rule.valid_until < today:
                continue
            if (
                rule.days_before_departure_min is not None
                and (
                    days_before_departure is None
                    or days_before_departure < rule.days_before_departure_min
                )
            ):
                continue
            if (
                rule.days_before_departure_max is not None
                and (
                    days_before_departure is None
                    or days_before_departure > rule.days_before_departure_max
                )
            ):
                continue
            applicable.append(rule)
        booking_rules = [rule for rule in applicable if rule.booking_id == booking.id]
        if booking_rules:
            applicable = booking_rules
        if len(applicable) > 1:
            raise InvalidStateError(
                "Multiple cancellation rules apply; resolve the rule configuration"
            )
        return applicable[0] if applicable else None

    async def cancellation(self, booking_id: int) -> BookingCancellation:
        return await run_in_threadpool(self._cancellation_sync, booking_id)

    def _cancellation_sync(self, booking_id: int) -> BookingCancellation:
        if self.repository.get(booking_id) is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        cancellation = self.payment_repository.get_cancellation(booking_id)
        if cancellation is None:
            raise NotFoundError(
                f"Cancellation for booking with id {booking_id} was not found"
            )
        return cancellation

    def _require_booking(self, booking_id: int, *, lock: bool = True) -> Booking:
        booking = (
            self.repository.get_for_update(booking_id)
            if lock
            else self.repository.get(booking_id)
        )
        if booking is None:
            raise NotFoundError(f"Booking with id {booking_id} was not found")
        return booking

    def _require_booking_traveler(
        self, booking_id: int, traveler_id: int
    ) -> BookingTraveler:
        traveler = self.session.get(BookingTraveler, traveler_id)
        if traveler is None or traveler.booking_id != booking_id:
            raise NotFoundError(
                f"Traveler with id {traveler_id} was not found in booking {booking_id}"
            )
        return traveler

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
                tour_item.flight_snapshot = None
        self.session.flush()
        active_items = self.repository.get_items(booking.id)
        if any(item.currency != booking.currency for item in active_items):
            raise InvalidStateError(
                "Booking items use incompatible currencies; currency conversion is not supported"
            )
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
        additional_total = sum(
            (
                item.line_total
                for item in booking.items
                if item.item_type in {"hotel", "flight"}
            ),
            start=Decimal("0.00"),
        )
        if any(item.currency != booking.currency for item in booking.items):
            raise InvalidStateError(
                "Booking items use incompatible currencies; currency conversion is not supported"
            )
        amount = (tour_total + additional_total).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        if amount > MAX_PRICE:
            raise InvalidStateError("The calculated booking price exceeds the limit")
        return amount

    @staticmethod
    def _has_unverified_flights(booking: Booking) -> bool:
        for item in booking.items:
            if item.item_type != "flight":
                continue
            offer = FlightOffer.model_validate_json(item.flight_snapshot or "")
            expiry = offer.expires_at
            if expiry is not None and expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if offer.price_check_status == "expired" or (
                expiry is not None and expiry <= datetime.now(timezone.utc)
            ):
                return True
            test_snapshot_allowed = (
                settings.flights_test_payment_enabled
                and offer.provider in {"manual", "travelpayouts"}
            )
            externally_verified = (
                offer.price_check_status == "verified" and not offer.is_cached
            )
            if not test_snapshot_allowed and not externally_verified:
                return True
        return False

    @staticmethod
    def _has_flights(booking: Booking) -> bool:
        return any(item.item_type == "flight" for item in booking.items)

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

    def _visa_clearance_satisfied(self, booking: Booking) -> bool:
        destinations = self._visa_destination_ids(booking)
        if not destinations or not booking.travelers:
            return False
        cases = self._visa_cases_for_booking(booking.id, destinations)
        indexed = {
            (case.booking_traveler_id, case.country_id): case for case in cases
        }
        for traveler in booking.travelers:
            for country_id in destinations:
                case = indexed.get((traveler.id, country_id))
                if case is None or case.visa_required is None:
                    return False
                if case.visa_required and case.status != "approved":
                    return False
        return True

    def _payment_visa_clearance_satisfied(self, booking: Booking) -> bool:
        destinations = self._visa_destination_ids(booking)
        if not destinations:
            return True
        return all(
            case.visa_required is not True or case.status == "approved"
            for case in self._visa_cases_for_booking(booking.id, destinations)
        )

    @staticmethod
    def _visa_destination_ids(booking: Booking) -> set[int]:
        if booking.tour is None:
            return set()
        return {booking.tour.country_id} | {
            leg.country_id for leg in booking.tour.legs
        }

    def _visa_cases_for_booking(
        self, booking_id: int, destination_ids: set[int]
    ) -> list[VisaCase]:
        statement = (
            select(VisaCase)
            .join(
                BookingTraveler,
                BookingTraveler.id == VisaCase.booking_traveler_id,
            )
            .where(
                BookingTraveler.booking_id == booking_id,
                VisaCase.country_id.in_(destination_ids),
            )
        )
        return list(self.session.scalars(statement).all())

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
