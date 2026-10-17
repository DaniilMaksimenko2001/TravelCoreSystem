from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tour_model import Tour
from app.repositories.base import BaseRepository


class TourRepository(BaseRepository[Tour]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Tour)

    def search(
        self,
        *,
        country_id: int | None = None,
        search: str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        is_active: bool | None = None,
    ) -> list[Tour]:
        statement = select(Tour)
        if country_id is not None:
            statement = statement.where(Tour.country_id == country_id)
        if search:
            statement = statement.where(Tour.name.ilike(f"%{search}%"))
        if min_price is not None:
            statement = statement.where(Tour.base_price >= min_price)
        if max_price is not None:
            statement = statement.where(Tour.base_price <= max_price)
        if is_active is not None:
            statement = statement.where(Tour.is_active == is_active)
        statement = statement.order_by(Tour.id)
        return list(self.session.scalars(statement).all())
