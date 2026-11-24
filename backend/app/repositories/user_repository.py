from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.user_model import User
from app.schemas.user_schema import UserCreate


def list_users(session: Session) -> list[User]:
    return list(session.scalars(select(User).order_by(User.id)).all())


def create_user(session: Session, data: UserCreate, password_hash: str) -> User:
    user = User(
        username=data.username,
        name=data.name,
        surname=data.surname,
        patronym=data.patronym,
        email=str(data.email),
        password_hash=password_hash,
        role=data.role,
    )
    session.add(user)
    return user


def find_user_by_username(session: Session, username: str) -> User | None:
    return session.scalar(select(User).where(User.username == username))


def find_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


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