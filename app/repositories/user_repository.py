from sqlalchemy.orm import Session
from app.models.models import User

class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, data):
        user = User(name=data.name, email=data.email)
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def get_all(self):
        return self.db.query(User).all()
