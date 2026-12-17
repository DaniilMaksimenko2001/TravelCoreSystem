from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.models.country_model import Country
from app.models.hotel_model import Hotel
from app.repositories.hotel_repository import HotelRepository
from app.schemas.hotel_schema import HotelCreate, HotelUpdate


class HotelService:
    def __init__(self, session: Session) -> None:
        self.repository = HotelRepository(session)
        self.session = session

    async def list(
        self,
        *,
        country_id: int | None = None,
        search: str | None = None,
        city: str | None = None,
        is_active: bool | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[Hotel], int]:
        return await run_in_threadpool(
            self.repository.search,
            country_id=country_id,
            search=search,
            city=city,
            is_active=is_active,
            skip=skip,
            limit=limit,
        )

    async def get(self, hotel_id: int) -> Hotel:
        return await run_in_threadpool(self._get_sync, hotel_id)

    def _get_sync(self, hotel_id: int) -> Hotel:
        hotel = self.repository.get(hotel_id)
        if hotel is None:
            raise NotFoundError(f"Hotel with id {hotel_id} was not found")
        return hotel

    async def create(self, data: HotelCreate) -> Hotel:
        return await run_in_threadpool(self._create_sync, data)

    def _create_sync(self, data: HotelCreate) -> Hotel:
        try:
            self._require_country(data.country_id)
            hotel = Hotel(**data.model_dump())
            self.repository.create(hotel)
            self.session.commit()
            self.session.refresh(hotel)
            return hotel
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError(
                "A hotel with this country, city and name already exists"
            ) from exc
        except Exception:
            self.session.rollback()
            raise

    async def update(self, hotel_id: int, data: HotelUpdate) -> Hotel:
        return await run_in_threadpool(self._update_sync, hotel_id, data)

    def _update_sync(self, hotel_id: int, data: HotelUpdate) -> Hotel:
        try:
            hotel = self.repository.get(hotel_id)
            if hotel is None:
                raise NotFoundError(f"Hotel with id {hotel_id} was not found")
            values = {
                key: value
                for key, value in data.model_dump(exclude_unset=True).items()
                if value is not None
            }
            if "country_id" in values:
                self._require_country(values["country_id"])
            for key, value in values.items():
                setattr(hotel, key, value)
            self.repository.update(hotel)
            self.session.commit()
            self.session.refresh(hotel)
            return hotel
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError(
                "A hotel with this country, city and name already exists"
            ) from exc
        except Exception:
            self.session.rollback()
            raise

    async def deactivate(self, hotel_id: int) -> None:
        await run_in_threadpool(self._deactivate_sync, hotel_id)

    def _deactivate_sync(self, hotel_id: int) -> None:
        try:
            hotel = self.repository.get(hotel_id)
            if hotel is None:
                raise NotFoundError(f"Hotel with id {hotel_id} was not found")
            hotel.is_active = False
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def _require_country(self, country_id: int) -> None:
        if self.session.get(Country, country_id) is None:
            raise NotFoundError(f"Country with id {country_id} was not found")
