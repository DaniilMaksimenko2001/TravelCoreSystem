from starlette.concurrency import run_in_threadpool

from app.core.security import verify_password, create_access_token
from app.models.user_model import User
from app.repositories.user_repository import get_user_by_username


async def login(username: str, password: str) -> tuple[str, User] | None:
    user = await run_in_threadpool(
        get_user_by_username,
        username
    )

    if user is None:
        return None

    if not user.is_active:
        return None

    if not verify_password(password, user.password_hash):
        return None

    access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role
    )
    return access_token, user