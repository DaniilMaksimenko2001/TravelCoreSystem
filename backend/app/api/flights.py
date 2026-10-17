from fastapi import APIRouter, Depends, HTTPException, Path, status

from app.core.dependencies import require_role
from app.schemas.flight_schema import (
    FlightPriceCheckResponse,
    FlightProvider,
    FlightSearchRequest,
    FlightSearchResponse,
    ProviderStatusResponse,
)
from app.services.flight_service import (
    SUPPORTED_SEARCH_STATUSES,
    FlightService,
)


router = APIRouter(prefix="/flights", tags=["Flights"])
flight_access = Depends(require_role("admin", "manager"))


@router.post(
    "/search",
    response_model=FlightSearchResponse,
    dependencies=[flight_access],
)
async def search_flights(data: FlightSearchRequest) -> FlightSearchResponse:
    result = await FlightService().search(data)
    if any(provider.status in SUPPORTED_SEARCH_STATUSES for provider in result.providers):
        return result

    statuses = [provider.status for provider in result.providers]
    if statuses and all(
        status_name == "unsupported_parameters" for status_name in statuses
    ):
        http_status = status.HTTP_422_UNPROCESSABLE_CONTENT
        message = "The selected provider does not support one or more search parameters."
    elif statuses and all(status_name == "not_configured" for status_name in statuses):
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE
        message = "No selected flight provider is configured."
    elif "unavailable" in statuses:
        http_status = status.HTTP_504_GATEWAY_TIMEOUT
        message = "No selected flight provider completed the search."
    else:
        http_status = status.HTTP_502_BAD_GATEWAY
        message = "No selected flight provider completed the search successfully."
    raise HTTPException(
        status_code=http_status,
        detail={
            "message": message,
            "providers": [
                provider.model_dump(mode="json") for provider in result.providers
            ],
        },
    )


@router.get(
    "/providers",
    response_model=ProviderStatusResponse,
    dependencies=[flight_access],
)
async def get_provider_status() -> ProviderStatusResponse:
    return FlightService().provider_status()


@router.post(
    "/offers/{provider}/{offer_id}/recheck",
    response_model=FlightPriceCheckResponse,
    dependencies=[flight_access],
)
async def recheck_flight_offer(
    provider: FlightProvider = Path(..., description="The provider that returned the offer"),
    offer_id: str = Path(..., min_length=1, max_length=200),
) -> FlightPriceCheckResponse:
    if provider == FlightProvider.ALL:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A specific provider is required to recheck an offer.",
        )
    return await FlightService().recheck_price(provider.value, offer_id)
