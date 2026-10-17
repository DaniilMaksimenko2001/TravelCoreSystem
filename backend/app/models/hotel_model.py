from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    Unicode,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.tables import Base


class Hotel(Base):
    __tablename__ = "hotels"
    __table_args__ = (
        CheckConstraint("stars BETWEEN 1 AND 5", name="ck_hotels_stars"),
        CheckConstraint("price_per_night > 0", name="ck_hotels_price_positive"),
        UniqueConstraint(
            "country_id", "city", "name", name="uq_hotels_country_city_name"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    city: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    stars: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    price_per_night: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
