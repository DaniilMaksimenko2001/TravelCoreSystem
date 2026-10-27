from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.models.client_model import Client
from app.repositories.client_repository import ClientRepository
from app.schemas.client_schema import ClientCreate, ClientUpdate


class ClientService:
    def __init__(self, session: Session) -> None:
        self.repository = ClientRepository(session)
        self.session = session

    async def list(self) -> list[Client]:
        return await run_in_threadpool(self._list_sync)

    def _list_sync(self) -> list[Client]:
        return self.repository.get_all()

    async def get(self, client_id: int) -> Client:
        return await run_in_threadpool(self._get_sync, client_id)

    def _get_sync(self, client_id: int) -> Client:
        client = self.repository.get(client_id)
        if client is None:
            raise NotFoundError(f"Client with id {client_id} was not found")
        return client

    async def create(self, client_data: ClientCreate) -> Client:
        return await run_in_threadpool(self._create_sync, client_data)

    def _create_sync(self, client_data: ClientCreate) -> Client:
        try:
            if self.repository.get_by_passport(client_data.passport) is not None:
                raise AlreadyExistsError("Client with this passport already exists")

            client = Client(**client_data.model_dump())
            self.repository.create(client)
            self.session.commit()
            self.session.refresh(client)
            return client
        except AlreadyExistsError:
            self.session.rollback()
            raise
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError("Client with this passport already exists") from exc
        except Exception:
            self.session.rollback()
            raise

    async def update(self, client_id: int, client_data: ClientUpdate) -> Client:
        return await run_in_threadpool(self._update_sync, client_id, client_data)

    def _update_sync(self, client_id: int, client_data: ClientUpdate) -> Client:
        try:
            client = self.repository.get(client_id)
            if client is None:
                raise NotFoundError(f"Client with id {client_id} was not found")

            values = {
                key: value
                for key, value in client_data.model_dump(exclude_unset=True).items()
                if value is not None
            }
            if "passport" in values:
                existing = self.repository.get_by_passport(values["passport"])
                if existing is not None and existing.id != client_id:
                    raise AlreadyExistsError("Client with this passport already exists")

            for key, value in values.items():
                setattr(client, key, value)

            self.repository.update(client)
            self.session.commit()
            self.session.refresh(client)
            return client
        except (AlreadyExistsError, NotFoundError):
            self.session.rollback()
            raise
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError("Client with this passport already exists") from exc
        except Exception:
            self.session.rollback()
            raise

    async def delete(self, client_id: int) -> None:
        await run_in_threadpool(self._delete_sync, client_id)

    def _delete_sync(self, client_id: int) -> None:
        try:
            client = self.repository.get(client_id)
            if client is None:
                raise NotFoundError(f"Client with id {client_id} was not found")

            # убираем объект из сессии, чтобы ORM не пытался сам его удалить
            self.session.expunge(client)

            self.session.execute(
                text("EXEC dbo.usp_delete_client @client_id = :id"),
                {"id": client_id},
            )
            self.session.commit()
        except NotFoundError:
            self.session.rollback()
            raise
        except Exception:
            self.session.rollback()
            raise
