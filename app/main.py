from fastapi import FastAPI, Depends
from app.db.database import SessionLocal, get_db
from app.models.models import User
from app.db.database import Base, engine
from app.api import router as api_router

app = FastAPI()
app.include_router(api_router, prefix="/api/v1")
# Base.metadata.create_all(bind=engine)
