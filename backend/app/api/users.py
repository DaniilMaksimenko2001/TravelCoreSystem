from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.schemas.user_schema import UserRead
from app.services.user_service import UserService


router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "",
    response_model=list[UserRead],
    dependencies=[Depends(require_role("admin"))],
)
async def list_users(session: Session = Depends(get_db)) -> list[UserRead]:
    users = await UserService(session).list()
    return [UserRead.model_validate(user) for user in users]
