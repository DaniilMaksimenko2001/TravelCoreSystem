from collections.abc import Callable
from fastapi import Depends, HTTPException, status
from app.core.security import get_current_user
from app.models.user_model import User
from collections.abc import Generator
from sqlalchemy.orm import Session
from app.db.database import SessionLocal

def require_role(*roles: str) -> Callable[..., User]:

    def checker(user=Depends(get_current_user)) -> User:
        if user.role.value not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

        return user

    return checker


def get_db() -> Generator[Session, None, None]:
    """Yield the request-scoped synchronous database session."""
    with SessionLocal() as session:
        yield session


__all__ = ["get_db", "require_role"]