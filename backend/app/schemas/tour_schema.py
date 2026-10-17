from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class TourCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    country_id: int = Field(gt=0)
    duration_days: int = Field(gt=0)
    base_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    is_active: bool = True


class TourUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    country_id: int | None = Field(default=None, gt=0)
    duration_days: int | None = Field(default=None, gt=0)
    base_price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    is_active: bool | None = None


class TourRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    country_id: int
    duration_days: int
    base_price: Decimal
    is_active: bool

    @field_serializer("base_price", when_used="json")
    def serialize_base_price(self, value: Decimal) -> float:
        return float(value)
