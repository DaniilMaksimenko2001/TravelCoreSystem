from fastapi import APIRouter
from app.schemas.user_schema import UserCreate
from app.services.user_service import (
    add_user_service,
    list_users_service,
    delete_user_service
)

router = APIRouter(prefix="/users")

@router.post("")
async def add_user(user: UserCreate):
    return await add_user_service(user.username)

@router.get("")
async def list_users():
    return await list_users_service()

@router.delete("/{user_id}")
async def remove_user(user_id: int):
    await delete_user_service(user_id)
    return {"status": "deleted"}

