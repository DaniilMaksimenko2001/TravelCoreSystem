from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class HotelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country_id: int = Field(gt=0)
    city: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=150)
    stars: int = Field(ge=1, le=5)
    price_per_night: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class HotelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country_id: int | None = Field(default=None, gt=0)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    stars: int | None = Field(default=None, ge=1, le=5)
    price_per_night: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )


class HotelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    country_id: int
    city: str
    name: str
    stars: int
    price_per_night: Decimal
    is_active: bool

    @field_serializer("price_per_night", when_used="json")
    def serialize_price_per_night(self, value: Decimal) -> str:
        return format(value, ".2f")


class HotelPage(BaseModel):
    items: list[HotelRead]
    total: int
    page: int
    size: int
