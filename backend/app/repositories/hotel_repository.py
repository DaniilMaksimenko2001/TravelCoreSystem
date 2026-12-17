from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.hotel_model import Hotel
from app.repositories.base import BaseRepository


class HotelRepository(BaseRepository[Hotel]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Hotel)

    def search(
        self,
        *,
        country_id: int | None = None,
        search: str | None = None,
        city: str | None = None,
        is_active: bool | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[Hotel], int]:
        statement = select(Hotel)
        count_statement = select(func.count()).select_from(Hotel)
        filters = []
        if country_id is not None:
            filters.append(Hotel.country_id == country_id)
        if search:
            filters.append(Hotel.name.ilike(f"%{search}%"))
        if city:
            filters.append(Hotel.city.ilike(f"%{city}%"))
        if is_active is not None:
            filters.append(Hotel.is_active == is_active)
        if filters:
            statement = statement.where(*filters)
            count_statement = count_statement.where(*filters)
        statement = statement.order_by(Hotel.id).offset(skip).limit(limit)
        return list(self.session.scalars(statement).all()), int(
            self.session.scalar(count_statement) or 0
        )
