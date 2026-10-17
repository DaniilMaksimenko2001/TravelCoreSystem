from decimal import Decimal

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import NotFoundError
from app.models.country_model import Country
from app.models.tour_model import Tour
from app.repositories.tour_repository import TourRepository
from app.schemas.tour_schema import TourCreate, TourUpdate


class TourService:
    def __init__(self, session: Session) -> None:
        self.repository = TourRepository(session)
        self.session = session

    async def list(
        self,
        *,
        country_id: int | None = None,
        search: str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        is_active: bool | None = None,
    ) -> list[Tour]:
        return await run_in_threadpool(
            self.repository.search,
            country_id=country_id,
            search=search,
            min_price=min_price,
            max_price=max_price,
            is_active=is_active,
        )

    async def get(self, tour_id: int) -> Tour:
        return await run_in_threadpool(self._get_sync, tour_id)

    def _get_sync(self, tour_id: int) -> Tour:
        tour = self.repository.get(tour_id)
        if tour is None:
            raise NotFoundError(f"Tour with id {tour_id} was not found")
        return tour

    async def create(self, data: TourCreate) -> Tour:
        return await run_in_threadpool(self._create_sync, data)

    def _create_sync(self, data: TourCreate) -> Tour:
        try:
            self._require_country(data.country_id)
            tour = Tour(**data.model_dump())
            self.repository.create(tour)
            self.session.commit()
            self.session.refresh(tour)
            return tour
        except Exception:
            self.session.rollback()
            raise

    async def update(self, tour_id: int, data: TourUpdate) -> Tour:
        return await run_in_threadpool(self._update_sync, tour_id, data)

    def _update_sync(self, tour_id: int, data: TourUpdate) -> Tour:
        try:
            tour = self.repository.get(tour_id)
            if tour is None:
                raise NotFoundError(f"Tour with id {tour_id} was not found")

            values = {
                key: value
                for key, value in data.model_dump(exclude_unset=True).items()
                if value is not None or key == "description"
            }
            if "country_id" in values:
                self._require_country(values["country_id"])
            for key, value in values.items():
                setattr(tour, key, value)
            self.repository.update(tour)
            self.session.commit()
            self.session.refresh(tour)
            return tour
        except Exception:
            self.session.rollback()
            raise

    async def delete(self, tour_id: int) -> None:
        await run_in_threadpool(self._delete_sync, tour_id)

    def _delete_sync(self, tour_id: int) -> None:
        try:
            tour = self.repository.get(tour_id)
            if tour is None:
                raise NotFoundError(f"Tour with id {tour_id} was not found")
            self.repository.delete(tour)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def _require_country(self, country_id: int) -> None:
        if self.session.get(Country, country_id) is None:
            raise NotFoundError(f"Country with id {country_id} was not found")
