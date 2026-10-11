from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.models.country_model import Country
from app.repositories.country_repository import CountryRepository
from app.schemas.country_schema import CountryCreate, CountryUpdate


class CountryService:
    def __init__(self, session: Session) -> None:
        """Create a country service for the supplied session."""
        self.repository = CountryRepository(session)
        self.session = session

    async def list(
        self, skip: int = 0, limit: int = 20, search: str | None = None
    ) -> tuple[list[Country], int]:
        """Return a page of countries and the matching total."""
        return await run_in_threadpool(self._list_sync, skip, limit, search)

    def _list_sync(
        self, skip: int, limit: int, search: str | None
    ) -> tuple[list[Country], int]:
        return (
            self.repository.search(name=search, skip=skip, limit=limit),
            self.repository.count(name=search),
        )

    async def get(self, country_id: int) -> Country:
        """Return one country by its ID."""
        return await run_in_threadpool(self._get_sync, country_id)

    def _get_sync(self, country_id: int) -> Country:
        country = self.repository.get(country_id)
        if country is None:
            raise NotFoundError(f"Country with id {country_id} was not found")
        return country

    async def create(self, country_data: CountryCreate) -> Country:
        """Create a country after checking its unique fields."""
        return await run_in_threadpool(self._create_sync, country_data)

    def _create_sync(self, country_data: CountryCreate) -> Country:
        try:
            if self.repository.get_by_name(country_data.name) is not None:
                raise AlreadyExistsError("Country with this name already exists")
            if self.repository.get_by_code(country_data.code) is not None:
                raise AlreadyExistsError("Country with this code already exists")

            country = Country(**country_data.model_dump())
            self.repository.create(country)
            self.session.commit()
            self.session.refresh(country)
            return country
        except AlreadyExistsError:
            self.session.rollback()
            raise
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError("Country name or code already exists") from exc
        except Exception:
            self.session.rollback()
            raise

    async def update(
        self, country_id: int, country_data: CountryUpdate
    ) -> Country:
        """Update a country after checking its unique fields."""
        return await run_in_threadpool(
            self._update_sync, country_id, country_data
        )

    def _update_sync(self, country_id: int, country_data: CountryUpdate) -> Country:
        try:
            country = self.repository.get(country_id)
            if country is None:
                raise NotFoundError(f"Country with id {country_id} was not found")

            values = {
                key: value
                for key, value in country_data.model_dump(exclude_unset=True).items()
                if value is not None
            }
            if "name" in values:
                existing = self.repository.get_by_name(values["name"])
                if existing is not None and existing.id != country_id:
                    raise AlreadyExistsError("Country with this name already exists")
            if "code" in values:
                existing = self.repository.get_by_code(values["code"])
                if existing is not None and existing.id != country_id:
                    raise AlreadyExistsError("Country with this code already exists")

            for key, value in values.items():
                setattr(country, key, value)
            self.repository.update(country)
            self.session.commit()
            self.session.refresh(country)
            return country
        except (AlreadyExistsError, NotFoundError):
            self.session.rollback()
            raise
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError("Country name or code already exists") from exc
        except Exception:
            self.session.rollback()
            raise

    async def delete(self, country_id: int) -> None:
        """Delete a country by its ID."""
        await run_in_threadpool(self._delete_sync, country_id)

    def _delete_sync(self, country_id: int) -> None:
        try:
            country = self.repository.get(country_id)
            if country is None:
                raise NotFoundError(f"Country with id {country_id} was not found")
            self.repository.delete(country)
            self.session.commit()
        except NotFoundError:
            self.session.rollback()
            raise
        except Exception:
            self.session.rollback()
            raise
