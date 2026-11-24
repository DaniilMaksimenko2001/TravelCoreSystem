from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import AlreadyExistsError
from app.core.security import hash_password
from app.models.user_model import User
from app.repositories.user_repository import (
    create_user,
    find_user_by_email,
    find_user_by_username,
    list_users,
)
from app.schemas.user_schema import UserCreate


class UserService:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def list(self) -> list[User]:
        return await run_in_threadpool(list_users, self.session)

    async def create(self, data: UserCreate) -> User:
        return await run_in_threadpool(self._create_sync, data)

    def _create_sync(self, data: UserCreate) -> User:
        try:
            if find_user_by_username(self.session, data.username) is not None:
                raise AlreadyExistsError("Пользователь с таким логином уже существует")
            if find_user_by_email(self.session, str(data.email)) is not None:
                raise AlreadyExistsError("Пользователь с таким email уже существует")

            user = create_user(
                self.session,
                data,
                hash_password(data.password),
            )
            self.session.commit()
            self.session.refresh(user)
            return user
        except AlreadyExistsError:
            self.session.rollback()
            raise
        except IntegrityError as exc:
            self.session.rollback()
            raise AlreadyExistsError(
                "Пользователь с таким логином или email уже существует"
            ) from exc
        except Exception:
            self.session.rollback()
            raise
