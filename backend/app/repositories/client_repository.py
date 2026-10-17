from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.client_model import Client
from app.repositories.base import BaseRepository


class ClientRepository(BaseRepository[Client]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Client)

    def get_by_passport(self, passport: str) -> Client | None:
        statement = select(Client).where(Client.passport == passport)
        return self.session.scalars(statement).one_or_none()

    def get_all(self) -> list[Client]:
        statement = select(Client).order_by(Client.id)
        return list(self.session.scalars(statement).all())
