from sqlalchemy.orm import Mapped, mapped_column
from app.db.tables import Base

class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    clientname: Mapped[str] = mapped_column()
