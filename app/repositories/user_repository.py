from sqlalchemy import select

from app.db.database import SessionLocal
from app.models.user_model import User


def get_user_by_id(user_id: int) -> User | None:
    with SessionLocal() as session:
        stmt = select(User).where(User.id == user_id)
        result = session.execute(stmt)
        return result.scalar_one_or_none()


def get_user_by_username(username: str) -> User | None:
    with SessionLocal() as session:
        stmt = select(User).where(User.username == username)
        result = session.execute(stmt)
        return result.scalar_one_or_none()


def get_user_by_email(email: str) -> User | None:
    with SessionLocal() as session:
        stmt = select(User).where(User.email == email)
        result = session.execute(stmt)
        return result.scalar_one_or_none()