from datetime import date, datetime
from decimal import Decimal
from enum import Enum
import json

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.core.settings import MAX_FLIGHTS_PER_BOOKING
from app.schemas.flight_schema import FlightOffer

class BookingStatus(str, Enum):
    DRAFT = "draft"
    VISA_PENDING = "visa_pending"
    AWAITING_PAYMENT = "awaiting_payment"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class BookingStep(str, Enum):
    TOUR = "tour"
    TRAVELERS = "travelers"
    HOTELS = "hotels"
    FLIGHTS = "flights"
    VISA = "visa"
    REVIEW = "review"
    PAYMENT = "payment"
    DOCUMENTS = "documents"


class BookingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organizer_client_id: int = Field(gt=0)
    tour_id: int = Field(gt=0)
    traveler_ids: list[int] = Field(default_factory=list, max_length=100)
    departure_date: date | None = None
    return_date: date | None = None

    @model_validator(mode="after")
    def validate_dates_and_travelers(self) -> "BookingCreate":
        if self.return_date and self.departure_date and self.return_date < self.departure_date:
            raise ValueError("return_date must be on or after departure_date")
        if len(self.traveler_ids) != len(set(self.traveler_ids)):
            raise ValueError("traveler_ids must not contain duplicates")
        if any(client_id <= 0 for client_id in self.traveler_ids):
            raise ValueError("traveler_ids must contain positive client IDs")
        return self


class BookingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tour_id: int | None = Field(default=None, gt=0)
    current_step: BookingStep | None = None
    departure_date: date | None = None
    return_date: date | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "BookingUpdate":
        if "tour_id" in self.model_fields_set and self.tour_id is None:
            raise ValueError("tour_id cannot be null")
        if "current_step" in self.model_fields_set and self.current_step is None:
            raise ValueError("current_step cannot be null")
        if self.return_date and self.departure_date and self.return_date < self.departure_date:
            raise ValueError("return_date must be on or after departure_date")
        return self


class BookingTravelerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: int = Field(gt=0)


class BookingSuspend(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason must not be blank")
        return value


class BookingResume(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_total_price: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )


class BookingCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=2000)


class BookingHotelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hotel_id: int = Field(gt=0)
    check_in: date
    check_out: date
    rooms: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_stay(self) -> "BookingHotelCreate":
        if self.check_out <= self.check_in:
            raise ValueError("check_out must be after check_in")
        return self


class BookingFlightCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selection_token: str = Field(min_length=1, max_length=20000)
    confirm_price_change: bool = False
    traveler_id: int = Field(gt=0)
    departure_at: datetime
    arrival_at: datetime

    @field_validator("departure_at", "arrival_at")
    @classmethod
    def require_naive_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is not None and value.utcoffset() is not None:
            raise ValueError("Flight times must not include a timezone")
        return value

    @model_validator(mode="after")
    def validate_flight_times(self) -> "BookingFlightCreate":
        if self.arrival_at <= self.departure_at:
            raise ValueError("arrival_at must be later than departure_at")
        return self


class BookingTravelerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    added_at: datetime


class BookingItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    traveler_id: int | None
    item_type: str
    description: str
    reference_id: int | None
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    currency: str
    hotel_id: int | None
    check_in: date | None
    check_out: date | None
    rooms: int | None
    flight_snapshot: FlightOffer | None = None

    @field_validator("flight_snapshot", mode="before")
    @classmethod
    def parse_flight_snapshot(cls, value: object) -> object:
        if isinstance(value, str):
            return json.loads(value)
        return value

    @field_serializer("unit_price", "line_total", when_used="json")
    def serialize_money(self, value: Decimal) -> str:
        return format(value, ".2f")


class BookingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    max_flights: int = MAX_FLIGHTS_PER_BOOKING
    organizer_client_id: int
    tour_id: int
    status: BookingStatus
    current_step: BookingStep
    total_price: Decimal
    currency: str
    departure_date: date | None
    return_date: date | None
    created_at: datetime
    updated_at: datetime
    suspended_at: datetime | None
    suspension_reason: str | None
    resumed_at: datetime | None
    resume_count: int
    travelers: list[BookingTravelerRead]
    items: list[BookingItemRead]
    warnings: list[str] = Field(default_factory=list)

    @field_serializer("total_price", when_used="json")
    def serialize_total_price(self, value: Decimal) -> str:
        return format(value, ".2f")

    @model_validator(mode="after")
    def describe_unverified_flights(self) -> "BookingRead":
        warnings = list(self.warnings)
        for item in self.items:
            offer = item.flight_snapshot
            if offer is None:
                continue
            if offer.price_check_status != "verified" or offer.is_cached:
                warnings.append(
                    f"Flight item {item.id} has an unverified price; availability is not confirmed."
                )
        self.warnings = list(dict.fromkeys(warnings))
        return self


class BookingStatusHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    old_status: BookingStatus | None
    new_status: BookingStatus
    actor_user_id: int | None
    changed_at: datetime
    reason: str | None
