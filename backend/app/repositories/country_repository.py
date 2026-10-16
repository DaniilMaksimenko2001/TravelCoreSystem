from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.country_model import Country
from app.repositories.base import BaseRepository


class CountryRepository(BaseRepository[Country]):
    def __init__(self, session: Session) -> None:
        """Create a country repository for the supplied session."""
        super().__init__(session, Country)

    def get_by_name(self, name: str) -> Country | None:
        """Return a country by its name."""
        statement = select(Country).where(Country.name == name)
        return self.session.scalars(statement).one_or_none()

    def get_by_code(self, code: str) -> Country | None:
        """Return a country by its ISO code."""
        statement = select(Country).where(Country.code == code)
        return self.session.scalars(statement).one_or_none()

    def search(
        self, name: str | None = None, skip: int = 0, limit: int = 100
    ) -> list[Country]:
        """Return countries matching a name substring."""
        statement = select(Country)
        if name:
            statement = statement.where(Country.name.ilike(f"%{name}%"))
        statement = statement.order_by(Country.id).offset(skip).limit(limit)
        return list(self.session.scalars(statement).all())

    def count(self, name: str | None = None) -> int:
        """Count countries matching a name substring."""
        statement = select(func.count()).select_from(Country)
        if name:
            statement = statement.where(Country.name.ilike(f"%{name}%"))
        return self.session.scalar(statement) or 0
