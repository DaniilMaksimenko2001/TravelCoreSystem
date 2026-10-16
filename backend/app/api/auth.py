from fastapi import APIRouter, HTTPException, status

from app.schemas.user_schema import UserLogin, Token, UserResponse
from app.services.auth_service import login

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


@router.post("/login", response_model=Token)
async def authenticate_user(user_data: UserLogin):
    result = await login(
        username=user_data.username,
        password=user_data.password
    )

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )

    access_token, user = result
    return Token(access_token=access_token, user=UserResponse.model_validate(user))
