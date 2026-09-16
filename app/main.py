from fastapi import FastAPI
from app.api.client import client_router
from app.db.database import engine
from app.db.tables import Base

app = FastAPI()
Base.metadata.create_all(bind=engine)
app.include_router(client_router)