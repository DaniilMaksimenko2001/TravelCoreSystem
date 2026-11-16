from collections.abc import Callable
from datetime import date, timedelta

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.settings import Settings
from app.schemas.flight_schema import FlightSearchRequest
from app.services.flight_service import FlightService


def search_request(**overrides: object) -> FlightSearchRequest:
    values: dict[str, object] = {
        "origin": "lhr",
        "destination": "jfk",
        "departure_date": (date.today() + timedelta(days=30)).isoformat(),
    }
    values.update(overrides)
    return FlightSearchRequest.model_validate(values)


def make_service(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    token: str = "test-travelpayouts-token",
    jwt_secret: str | None = None,
) -> FlightService:
    return FlightService(
        configuration=Settings(
            travelpayouts_token=SecretStr(token),
            jwt_secret_key=SecretStr(jwt_secret) if jwt_secret else None,
        ),
        transport=httpx.MockTransport(handler),
    )


def test_flight_search_request_validation() -> None:
    request = search_request()
    assert request.origin == "LHR"
    assert request.destination == "JFK"

    with pytest.raises(ValidationError):
        search_request(origin="London")
    with pytest.raises(ValidationError):
        search_request(departure_date=(date.today() - timedelta(days=1)).isoformat())

    with pytest.raises(ValidationError):
        search_request(return_date=(date.today() + timedelta(days=40)).isoformat())


@pytest.mark.anyio
async def test_travelpayouts_search_normalizes_cached_offer_and_uses_one_way() -> None:
    departure = date.today() + timedelta(days=30)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/v2/prices/latest"
        assert request.url.params["one_way"] == "true"
        assert request.headers["x-access-token"] == "test-travelpayouts-token"
        return httpx.Response(
            200,
            json={
                "success": True,
                "currency": "USD",
                "data": [
                    {
                        "value": 200,
                        "origin": "LHR",
                        "destination": "JFK",
                        "depart_date": departure.isoformat(),
                        "number_of_changes": 1,
                        "actual": False,
                        "found_at": "2026-10-01T12:00:00Z",
                    }
                ],
            },
        )

    response = await make_service(handler).search(
        search_request(departure_date=departure.isoformat())
    )
    assert response.providers[0].status == "success"
    assert len(response.offers) == 1
    assert response.offers[0].provider == "travelpayouts"
    assert response.offers[0].total_price == 200
    assert response.offers[0].currency == "USD"
    assert response.offers[0].itineraries[0].stops == 1
    assert response.offers[0].is_cached is True
    assert response.offers[0].price_check_status == "stale"


@pytest.mark.anyio
async def test_search_selection_token_round_trip() -> None:
    departure = date.today() + timedelta(days=30)

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "currency": "USD",
                "data": [
                    {
                        "value": 120,
                        "origin": "LHR",
                        "destination": "JFK",
                        "depart_date": departure.isoformat(),
                        "number_of_changes": 0,
                    }
                ],
            },
        )

    service = make_service(handler, jwt_secret="test-selection-signing-secret")
    response = await service.search(
        search_request(departure_date=departure.isoformat())
    )
    offer = response.offers[0]
    assert offer.selection_token is not None
    restored = service.resolve_selection_token(offer.selection_token)
    assert restored.offer_id == offer.offer_id
    assert restored.total_price == offer.total_price
    assert restored.selection_token is None


@pytest.mark.anyio
async def test_travelpayouts_search_handles_empty_partial_and_provider_errors() -> None:
    def empty(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"success": True, "data": []})

    response = await make_service(empty).search(search_request())
    assert response.offers == []
    assert response.providers[0].status == "no_results"

    def partial(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"success": True, "data": [{"depart_date": "not-a-date"}]},
        )

    response = await make_service(partial).search(search_request())
    assert response.offers == []
    assert response.providers[0].status == "partial"

    def unauthorized(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    response = await make_service(unauthorized).search(search_request())
    assert response.offers == []
    assert response.providers[0].status == "unauthorized"


def test_travelpayouts_result_filtering_and_stable_identity() -> None:
    request = search_request()
    cached = {
        "depart_date": request.departure_date.isoformat(),
        "value": 120,
        "airline": "XX",
        "flight_number": 123,
        "number_of_changes": 0,
    }
    first = FlightService._normalize_offer(cached, request, "USD")
    changed = FlightService._normalize_offer(
        {**cached, "value": 140}, request, "USD"
    )
    assert first is not None and changed is not None
    assert first.offer_id == changed.offer_id
    assert first.total_price != changed.total_price
    two_passengers = FlightService._normalize_offer(
        cached, search_request(passenger_count=2), "USD"
    )
    assert two_passengers is not None
    assert two_passengers.total_price == 120
    assert two_passengers.passenger_count == 1
    assert FlightService._normalize_offer(
        {**cached, "depart_date": (request.departure_date + timedelta(days=1)).isoformat()},
        request,
        "USD",
    ) is None


@pytest.mark.anyio
async def test_travelpayouts_timeout_retries_once_without_exposing_provider_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls = 0

    def timeout(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("private request data")

    response = await make_service(timeout).search(search_request())
    assert calls == 2
    assert response.providers[0].status == "unavailable"
    assert "private request data" not in str(response.model_dump())
    assert "private request data" not in caplog.text
