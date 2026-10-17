from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator


class TourLegCreate(BaseModel):
    position: int = Field(ge=1)
    country_id: int = Field(gt=0)
    city: str = Field(min_length=1, max_length=100)
    arrive_date: date
    depart_date: date

    @model_validator(mode="after")
    def validate_dates(self) -> "TourLegCreate":
        if self.depart_date < self.arrive_date:
            raise ValueError("depart_date must be on or after arrive_date")
        return self


class TourLegRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tour_id: int
    position: int
    country_id: int
    city: str
    arrive_date: date
    depart_date: date


class TourCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    country_id: int = Field(gt=0)
    duration_days: int = Field(gt=0)
    base_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    is_active: bool = True
    type: Literal["hot", "custom"]
    client_id: int | None = Field(default=None, gt=0)
    seats_total: int | None = Field(default=None, ge=1)
    hot_until: date | None = None
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_type_and_dates(self) -> "TourCreate":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if self.type == "hot":
            if self.client_id is not None or self.seats_total is None or self.hot_until is None:
                raise ValueError(
                    "Hot tours require seats_total and hot_until and cannot have a client_id"
                )
            if self.hot_until > self.start_date:
                raise ValueError("hot_until must be on or before start_date")
        elif self.type == "custom":
            if self.client_id is None or self.seats_total is not None or self.hot_until is not None:
                raise ValueError(
                    "Custom tours require client_id and cannot have seats_total or hot_until"
                )
        return self


class TourUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    country_id: int | None = Field(default=None, gt=0)
    duration_days: int | None = Field(default=None, gt=0)
    base_price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    is_active: bool | None = None
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_nonnull_dates(self) -> "TourUpdate":
        if "start_date" in self.model_fields_set and self.start_date is None:
            raise ValueError("start_date cannot be null")
        if "end_date" in self.model_fields_set and self.end_date is None:
            raise ValueError("end_date cannot be null")
        return self


class TourRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    country_id: int
    duration_days: int
    base_price: Decimal
    is_active: bool
    type: str
    client_id: int | None
    seats_total: int | None
    hot_until: date | None
    start_date: date
    end_date: date
    seats_available: int | None = None
    legs: list[TourLegRead] = Field(default_factory=list)

    @field_serializer("base_price", when_used="json")
    def serialize_base_price(self, value: Decimal) -> float:
        return float(value)
