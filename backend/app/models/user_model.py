from datetime import datetime
from enum import Enum

from sqlalchemy import String, Integer, Boolean, DateTime, Enum as SqlEnum, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.db.tables import Base


class UserRole(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    surname: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    patronym: Mapped[str | None] = mapped_column(Unicode(50), nullable=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(SqlEnum(UserRole, values_callable=lambda enum: [e.value for e in enum]), default=UserRole.MANAGER, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)