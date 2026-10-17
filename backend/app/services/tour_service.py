from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import InvalidStateError, NotFoundError
from app.models.client_model import Client
from app.models.country_model import Country
from app.models.tour_model import Tour, TourLeg
from app.repositories.tour_repository import TourRepository
from app.schemas.tour_schema import TourCreate, TourLegCreate, TourUpdate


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
        tour_type: str | None = None,
        client_id: int | None = None,
        hot_only: bool = False,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Tour]:
        return await run_in_threadpool(
            self.repository.search,
            country_id=country_id,
            search=search,
            min_price=min_price,
            max_price=max_price,
            is_active=is_active,
            tour_type=tour_type,
            client_id=client_id,
            hot_only=hot_only,
            offset=offset,
            limit=limit,
        )

    async def get(self, tour_id: int) -> Tour:
        return await run_in_threadpool(self._get_sync, tour_id)

    def _get_sync(self, tour_id: int) -> Tour:
        tour = self.repository.get(tour_id)
        if tour is None:
            raise NotFoundError(f"Tour with id {tour_id} was not found")
        return tour

    async def get_detail(self, tour_id: int) -> tuple[Tour, int | None]:
        return await run_in_threadpool(self._get_detail_sync, tour_id)

    def _get_detail_sync(self, tour_id: int) -> tuple[Tour, int | None]:
        tour = self._get_sync(tour_id)
        return tour, self.repository.seats_available(tour)

    async def create(self, data: TourCreate) -> Tour:
        return await run_in_threadpool(self._create_sync, data)

    def _create_sync(self, data: TourCreate) -> Tour:
        try:
            self._require_country(data.country_id)
            self._validate_tour_owner(data.type, data.client_id)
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
            new_start = values.get("start_date", tour.start_date)
            new_end = values.get("end_date", tour.end_date)
            if new_end < new_start:
                raise InvalidStateError("Tour end_date must be on or after start_date")
            if tour.type == "hot" and tour.hot_until > new_start:
                raise InvalidStateError(
                    "Tour start_date cannot be before hot_until"
                )
            for leg in tour.legs:
                if leg.arrive_date < new_start or leg.depart_date > new_end:
                    raise InvalidStateError(
                        "Tour dates cannot exclude an existing leg"
                    )
            for key, value in values.items():
                setattr(tour, key, value)
            self.repository.update(tour)
            self.session.commit()
            self.session.refresh(tour)
            return tour
        except Exception:
            self.session.rollback()
            raise

    async def replace_legs(
        self, tour_id: int, legs: list[TourLegCreate]
    ) -> Tour:
        return await run_in_threadpool(self._replace_legs_sync, tour_id, legs)

    def _replace_legs_sync(
        self, tour_id: int, legs: list[TourLegCreate]
    ) -> Tour:
        try:
            tour = self.repository.get_for_update(tour_id)
            if tour is None:
                raise NotFoundError(f"Tour with id {tour_id} was not found")
            if self.repository.has_non_cancelled_bookings(tour_id):
                raise InvalidStateError(
                    "Tour legs cannot be changed while non-cancelled bookings exist"
                )

            previous_departure: date | None = None
            for expected_position, leg in enumerate(legs, start=1):
                if leg.position != expected_position:
                    raise InvalidStateError(
                        "Tour leg positions must start at 1 and be consecutive"
                    )
                if self.session.get(Country, leg.country_id) is None:
                    raise NotFoundError(
                        f"Country with id {leg.country_id} was not found"
                    )
                if (
                    leg.arrive_date < tour.start_date
                    or leg.depart_date > tour.end_date
                ):
                    raise InvalidStateError(
                        "Tour leg dates must be within the tour dates"
                    )
                if (
                    previous_departure is not None
                    and leg.arrive_date < previous_departure
                ):
                    raise InvalidStateError(
                        "A tour leg cannot start before the previous leg departs"
                    )
                previous_departure = leg.depart_date

            tour.legs.clear()
            self.session.flush()
            self.session.add_all(
                [
                    TourLeg(
                        tour_id=tour_id,
                        position=leg.position,
                        country_id=leg.country_id,
                        city=leg.city,
                        arrive_date=leg.arrive_date,
                        depart_date=leg.depart_date,
                    )
                    for leg in legs
                ]
            )
            self.session.commit()
            return self._get_sync(tour_id)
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

    def _validate_tour_owner(self, tour_type: str, client_id: int | None) -> None:
        if tour_type == "custom" and (
            client_id is None or self.session.get(Client, client_id) is None
        ):
            raise NotFoundError(f"Client with id {client_id} was not found")
