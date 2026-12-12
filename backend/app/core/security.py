from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.settings import settings
from app.models.user_model import UserRole
from app.repositories.user_repository import get_user_by_id


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

#oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


def _get_jwt_secret() -> str:
    secret = settings.jwt_secret_key
    if secret is None:
        raise RuntimeError("TRAVELCORE_JWT_SECRET_KEY is not configured")
    return secret.get_secret_value() if hasattr(secret, "get_secret_value") else str(secret)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def create_access_token(user_id: int, username: str, role: UserRole) -> str:
    secret = _get_jwt_secret()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)

    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role.value,
        "exp": expire.timestamp(),
    }

    return jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict | None:
    secret = settings.jwt_secret_key
    if secret is None:
        return None

    try:
        return jwt.decode(
            token,
            secret.get_secret_value() if hasattr(secret, "get_secret_value") else str(secret),
            algorithms=[settings.jwt_algorithm],
        )
    except (JWTError, TypeError, ValueError):
        return None


def get_current_user(token: str = Depends(oauth2_scheme)):
    payload = decode_access_token(token)

    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})

    user_id = payload.get("sub")

    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"})

    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user ID", headers={"WWW-Authenticate": "Bearer"})

    user = get_user_by_id(user_id)

    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found", headers={"WWW-Authenticate": "Bearer"})

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is inactive")

    return user