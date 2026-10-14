from sqlalchemy import String, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.db.tables import Base


class Country(Base):
    __tablename__ = "countries"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Unicode(100), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(Unicode(3), unique=True, nullable=False)
