from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator


class FlightSegment(BaseModel):
    origin: str | None = None
    destination: str | None = None
    departure_at: datetime | None = None
    arrival_at: datetime | None = None
    carrier: str | None = None
    flight_number: str | None = None
    cabin_class: str | None = None
    baggage: list[str] = Field(default_factory=list)


class FlightItinerary(BaseModel):
    origin: str | None = None
    destination: str | None = None
    departure_date: date | None = None
    departure_at: datetime | None = None
    arrival_at: datetime | None = None
    duration_minutes: int | None = None
    stops: int | None = None
    segments: list[FlightSegment] = Field(default_factory=list)


class FlightOffer(BaseModel):
    provider: Literal["manual"] = "manual"
    offer_id: str
    itineraries: list[FlightItinerary] = Field(default_factory=list)
    carrier: str | None = None
    flight_numbers: list[str] = Field(default_factory=list)
    cabin_class: str | None = None
    currency: str = Field(min_length=3, max_length=3)
    total_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

    @field_serializer("total_price", when_used="json")
    def serialize_total_price(self, value: Decimal) -> str:
        return format(value, ".2f")


class ManualFlightSegmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    departure_at: datetime
    arrival_at: datetime
    carrier: str = Field(min_length=1, max_length=100)
    flight_number: str | None = Field(default=None, max_length=30)

    @field_validator("origin", "destination")
    @classmethod
    def normalize_airport(cls, value: str) -> str:
        value = value.strip().upper()
        if not value.isascii() or not value.isalpha() or len(value) != 3:
            raise ValueError("Airport codes must be three-letter IATA codes")
        return value

    @field_validator("departure_at", "arrival_at")
    @classmethod
    def require_naive_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is not None and value.utcoffset() is not None:
            raise ValueError("Flight times must not include a timezone")
        return value

    @model_validator(mode="after")
    def validate_times(self) -> "ManualFlightSegmentCreate":
        if self.arrival_at <= self.departure_at:
            raise ValueError("arrival_at must be later than departure_at")
        return self


class ManualFlightCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    traveler_id: int = Field(gt=0)
    segments: list[ManualFlightSegmentCreate] = Field(min_length=1, max_length=4)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(min_length=3, max_length=3)
    cabin_class: Literal["economy", "business", "first"] | None = None

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if len(value) != 3 or not value.isascii() or not value.isalpha():
            raise ValueError("currency must be a three-letter code")
        return value
