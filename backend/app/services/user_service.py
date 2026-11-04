from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.models.user_model import User
from app.repositories.user_repository import list_users


class UserService:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def list(self) -> list[User]:
        return await run_in_threadpool(list_users, self.session)
