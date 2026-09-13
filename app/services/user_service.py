from starlette.concurrency import run_in_threadpool
from app.repositories.user_repository import (
    create_user,
    get_users,
    delete_user
)

async def add_user_service(username: str):
    return await run_in_threadpool(create_user, username)

async def list_users_service():
    return await run_in_threadpool(get_users)

async def delete_user_service(user_id: int):
    return await run_in_threadpool(delete_user, user_id)
