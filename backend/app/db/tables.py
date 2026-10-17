from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def register_models() -> None:
    from app.models.client_model import Client
    from app.models.country_model import Country
    from app.models.hotel_model import Hotel
    from app.models.tour_model import Tour
    from app.models.tour_model import TourLeg
    from app.models.user_model import User
    from app.models.booking_model import (
        Booking,
        BookingItem,
        BookingStatusHistory,
        BookingTraveler,
    )

    _ = (
        Client,
        Country,
        Hotel,
        Tour,
        TourLeg,
        User,
        Booking,
        BookingItem,
        BookingStatusHistory,
        BookingTraveler,
    )
