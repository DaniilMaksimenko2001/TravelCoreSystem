from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, field_serializer


class BookingCountryReportRead(BaseModel):
    country_id: int
    country_name: str
    bookings_total: int
    bookings_confirmed: int
    bookings_cancelled: int
    revenue: Decimal
    currency: str

    @field_serializer("revenue", when_used="json")
    def serialize_revenue(self, value: Decimal) -> str:
        return format(value, ".2f")


class BookingMonthReportRead(BaseModel):
    month: str
    total_bookings: int
    total_price: Decimal
    in_progress_count: int
    in_progress_total: Decimal
    in_progress_percent: Decimal
    completed_count: int
    completed_total: Decimal
    completed_percent: Decimal
    cancelled_count: int
    cancelled_total: Decimal
    cancelled_percent: Decimal
    expired_count: int
    expired_total: Decimal
    expired_percent: Decimal

    @field_serializer(
        "total_price",
        "in_progress_total",
        "in_progress_percent",
        "completed_total",
        "completed_percent",
        "cancelled_total",
        "cancelled_percent",
        "expired_total",
        "expired_percent",
        when_used="json",
    )
    def serialize_decimal(self, value: Decimal) -> str:
        return format(value, ".2f")


class CountryRevenueItemRead(BaseModel):
    country_id: int
    country_name: str
    bookings_count: int
    revenue: Decimal
    currency: str
    revenue_percent: Decimal

    @field_serializer("revenue", "revenue_percent", when_used="json")
    def serialize_decimal(self, value: Decimal) -> str:
        return format(value, ".2f")


class CountryRevenueReportRead(BaseModel):
    items: list[CountryRevenueItemRead]
    total_revenue: Decimal
    currency: str

    @field_serializer("total_revenue", when_used="json")
    def serialize_total_revenue(self, value: Decimal) -> str:
        return format(value, ".2f")


class BookingStatusShareRead(BaseModel):
    status: str
    label: str
    category: Literal["in_progress", "completed", "cancelled", "expired"]
    booking_count: int
    total_price: Decimal
    percentage: Decimal

    @field_serializer("total_price", "percentage", when_used="json")
    def serialize_decimal(self, value: Decimal) -> str:
        return format(value, ".2f")


class BookingStatusReportRead(BaseModel):
    statuses: list[BookingStatusShareRead]
    total_bookings: int
    total_price: Decimal
    average_check: Decimal
    cancelled_count: int
    net_revenue: Decimal
    currency: str

    @field_serializer(
        "total_price", "average_check", "net_revenue", when_used="json"
    )
    def serialize_decimal(self, value: Decimal) -> str:
        return format(value, ".2f")
