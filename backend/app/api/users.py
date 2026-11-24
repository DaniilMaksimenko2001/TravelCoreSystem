from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db, require_role
from app.core.exceptions import AlreadyExistsError
from app.schemas.user_schema import UserCreate, UserRead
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


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role("admin"))],
)
async def create_user(
    data: UserCreate, session: Session = Depends(get_db)
) -> UserRead:
    try:
        user = await UserService(session).create(data)
    except AlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return UserRead.model_validate(user)
