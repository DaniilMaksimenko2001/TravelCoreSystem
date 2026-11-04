from fastapi import FastAPI
from app.api.bookings import router as bookings_router
from app.api.client import client_router
from app.api.auth import router as auth_router
from app.api.countries import router as countries_router
from app.api.hotels import router as hotels_router
from app.api.flights import router as flights_router
from app.api.tours import router as tours_router
from app.api.visa_cases import router as visa_cases_router
from app.api.payments import router as payments_router
from app.api.reports import router as reports_router
from app.api.users import router as users_router
from app.core.middleware import AuthMiddleware
from app.db.database import engine
from app.db.tables import Base, register_models

app = FastAPI()
register_models()
Base.metadata.create_all(bind=engine)
app.include_router(client_router)
app.include_router(auth_router)
app.include_router(countries_router)
app.include_router(tours_router)
app.include_router(hotels_router)
app.include_router(bookings_router)
app.include_router(flights_router)
app.include_router(visa_cases_router)
app.include_router(payments_router)
app.include_router(reports_router)
app.include_router(users_router)
app.add_middleware(AuthMiddleware)