from sqlalchemy import select
from app.db.database import SessionLocal
from app.models.client_model import Client

def create_client(name: str, surname: str, email: str, phone: str, passport: str):
    with SessionLocal() as session:
        client = Client(name=name, surname=surname, email=email, phone=phone, passport=passport)
        session.add(client)
        session.commit()
        session.refresh(client)
        return client

def get_clients():
    with SessionLocal() as session:
        stmt = select(Client)
        return session.scalars(stmt).all()

def delete_client(client_id: int):
    with SessionLocal() as session:
        client = session.get(Client, client_id)
        if client:
            session.delete(client)
            session.commit()
            return True
        return False
