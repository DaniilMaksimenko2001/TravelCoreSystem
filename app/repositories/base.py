from typing import Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.tables import Base


ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    def __init__(self, session: Session, model: type[ModelT]) -> None:
        """Bind the repository to a session and mapped model."""
        self.session = session
        self.model = model

    def get(self, entity_id: int) -> ModelT | None:
        """Return an entity by its primary key."""
        return self.session.get(self.model, entity_id)

    def get_all(self, skip: int = 0, limit: int = 100) -> list[ModelT]:
        """Return a paginated collection of entities."""
        statement = select(self.model).offset(skip).limit(limit)
        return list(self.session.scalars(statement).all())

    def create(self, entity: ModelT) -> ModelT:
        """Add an entity to the current transaction."""
        self.session.add(entity)
        return entity

    def update(self, entity: ModelT) -> ModelT:
        """Add an updated entity to the current transaction."""
        self.session.add(entity)
        return entity

    def delete(self, entity: ModelT) -> None:
        """Mark an entity for deletion in the current transaction."""
        self.session.delete(entity)
