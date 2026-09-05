from sqlalchemy.orm import Session
from app.repositories.user_repository import UserRepository

class UserService:
    def __init__(self, db: Session):
        self.repo = UserRepository(db)

    def create_user(self, user_data):
        return self.repo.create(user_data)

    def get_users(self):
        return self.repo.get_all()
