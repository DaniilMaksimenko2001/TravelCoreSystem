from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator


class FlightProvider(str, Enum):
    DUFFEL = "duffel"
    TRAVELPAYOUTS = "travelpayouts"
    ALL = "all"


class FlightSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    departure_date: date
    return_date: date | None = None
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    infants: int = Field(default=0, ge=0, le=9)
    cabin_class: Literal["economy", "premium_economy", "business", "first"] = "economy"
    currency: str = Field(default="USD", min_length=3, max_length=3)
    limit: int = Field(default=20, ge=1, le=50)
    provider: FlightProvider = FlightProvider.ALL
    max_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    max_stops: int | None = Field(default=None, ge=0, le=8)
    max_duration_minutes: int | None = Field(default=None, ge=1, le=10080)
    sort_by: Literal["price", "duration"] = "price"

    @field_validator("origin", "destination")
    @classmethod
    def normalize_airport(cls, value: str) -> str:
        value = value.strip().upper()
        if not value.isalpha() or len(value) != 3:
            raise ValueError("Airport codes must be three-letter IATA codes")
        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if len(value) != 3 or not value.isascii() or not value.isalpha():
            raise ValueError("currency must be a three-letter code")
        return value

    @model_validator(mode="after")
    def validate_route_dates_and_passengers(self) -> "FlightSearchRequest":
        if self.origin == self.destination:
            raise ValueError("origin and destination must be different")
        if self.departure_date < date.today():
            raise ValueError("departure_date cannot be in the past")
        if self.return_date is not None and self.return_date < self.departure_date:
            raise ValueError("return_date must be on or after departure_date")
        if self.adults + self.children + self.infants > 9:
            raise ValueError("The total passenger count cannot exceed 9")
        if self.infants > self.adults:
            raise ValueError("The number of infants cannot exceed the number of adults")
        return self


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
    return_date: date | None = None
    departure_at: datetime | None = None
    arrival_at: datetime | None = None
    duration_minutes: int | None = None
    stops: int | None = None
    segments: list[FlightSegment] = Field(default_factory=list)


class FlightOffer(BaseModel):
    provider: Literal["duffel", "travelpayouts"]
    offer_id: str
    source_id_is_generated: bool = False
    itineraries: list[FlightItinerary] = Field(default_factory=list)
    carrier: str | None = None
    flight_numbers: list[str] = Field(default_factory=list)
    fare_brand: str | None = None
    cabin_class: str | None = None
    currency: str = Field(min_length=3, max_length=3)
    total_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    price_scope: Literal["all_passengers", "single_adult"]
    passenger_count: int = Field(ge=1, le=9)
    received_at: datetime
    expires_at: datetime | None = None
    is_cached: bool = False
    is_test: bool | None = None
    source_found_at: datetime | None = None
    price_check_status: Literal[
        "not_checked", "stale", "expired", "unsupported", "verified"
    ]
    warnings: list[str] = Field(default_factory=list)
    selection_token: str | None = None

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if len(value) != 3 or not value.isascii() or not value.isalpha():
            raise ValueError("currency must be a three-letter code")
        return value

    @field_serializer("total_price", when_used="json")
    def serialize_total_price(self, value: Decimal) -> str:
        return format(value, ".2f")


class ProviderSearchStatus(BaseModel):
    provider: Literal["duffel", "travelpayouts"]
    status: Literal[
        "success",
        "no_results",
        "partial",
        "not_configured",
        "unauthorized",
        "unsupported_parameters",
        "unavailable",
        "invalid_response",
    ]
    result_count: int = 0
    message: str | None = None


class FlightSearchResponse(BaseModel):
    offers: list[FlightOffer]
    providers: list[ProviderSearchStatus]
    warnings: list[str] = Field(default_factory=list)


class ProviderConfiguration(BaseModel):
    provider: Literal["duffel", "travelpayouts"]
    configured: bool
    cached_results: bool
    price_recheck_supported: bool = False


class ProviderStatusResponse(BaseModel):
    providers: list[ProviderConfiguration]


class FlightPriceCheckResponse(BaseModel):
    provider: Literal["duffel", "travelpayouts"]
    offer_id: str
    status: Literal["unsupported", "expired"]
    message: str
