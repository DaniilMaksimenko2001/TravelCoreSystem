from fastapi import FastAPI
from app.api.client import client_router
from app.api.auth import router as auth_router
from app.core.middleware import AuthMiddleware
from app.db.database import engine
from app.db.tables import Base

app = FastAPI()
Base.metadata.create_all(bind=engine)
app.include_router(client_router)
app.include_router(auth_router)
app.add_middleware(AuthMiddleware)