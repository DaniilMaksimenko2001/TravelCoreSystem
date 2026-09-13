from fastapi import FastAPI
from app.api.user import router as user_router
from app.db.database import engine
from app.db.tables import Base

app = FastAPI()
Base.metadata.create_all(bind=engine)
app.include_router(user_router)