from sqlalchemy import select, text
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

    def delete_by_id(self, client_id: int) -> bool:
        client = self.get(client_id)
        if client is None:
            return False

        if self.session.get_bind().dialect.name == "sqlite":
            self.session.delete(client)
        else:
            self.session.expunge(client)
            self.session.execute(
                text("EXEC dbo.usp_delete_client @client_id = :id"),
                {"id": client_id},
            )
        return True
