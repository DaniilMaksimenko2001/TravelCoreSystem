from sqlalchemy import select
from app.db.database import SessionLocal
from app.models.user_model import User

def create_user(username: str):
    with SessionLocal() as session:
        user = User(username=username)
        session.add(user)
        session.commit()
        session.refresh(user)
        return user

def get_users():
    with SessionLocal() as session:
        stmt = select(User)
        return session.scalars(stmt).all()

def delete_user(user_id: int):
    with SessionLocal() as session:
        user = session.get(User, user_id)
        if user:
            session.delete(user)
            session.commit()
            return True
        return False
