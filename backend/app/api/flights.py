from fastapi import APIRouter, Depends

from app.core.dependencies import get_current_user
from app.schemas.flight_schema import (
    FlightSearchRequest,
    FlightSearchResponse,
    ProviderStatusResponse,
)
from app.services.flight_service import FlightService

router = APIRouter(prefix="/flights", tags=["Flights"])


@router.post("/search", response_model=FlightSearchResponse)
async def search_flights(
    payload: FlightSearchRequest,
    user=Depends(get_current_user),
) -> FlightSearchResponse:
    return await FlightService().search(payload)


@router.get("/providers", response_model=ProviderStatusResponse)
async def get_provider_status(
    user=Depends(get_current_user),
) -> ProviderStatusResponse:
    return FlightService().provider_status()