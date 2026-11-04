from decimal import Decimal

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
