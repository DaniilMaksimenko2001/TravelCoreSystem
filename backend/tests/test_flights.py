from collections.abc import Callable
from datetime import date, timedelta
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.api.flights import router as flights_router
from app.core.security import get_current_user
from app.core.settings import Settings
from app.models.user_model import UserRole
from app.schemas.flight_schema import FlightOffer, FlightProvider, FlightSearchRequest
from app.services.flight_service import FlightService


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def search_request(**overrides: object) -> FlightSearchRequest:
    values: dict[str, object] = {
        "origin": "lhr",
        "destination": "jfk",
        "departure_date": (date.today() + timedelta(days=30)).isoformat(),
        "provider": "duffel",
    }
    values.update(overrides)
    return FlightSearchRequest.model_validate(values)


def duffel_response(
    price: str = "320.00", expires_at: str | None = None
) -> dict:
    offer = {
        "id": "off_test123",
        "total_amount": price,
        "total_currency": "USD",
        "owner": {"name": "Test Air"},
        "slices": [
            {
                "segments": [
                    {
                        "origin": {"iata_code": "LHR"},
                        "destination": {"iata_code": "JFK"},
                        "departing_at": "2026-12-15T10:00:00Z",
                        "arriving_at": "2026-12-15T18:00:00Z",
                        "operating_carrier": {"name": "Test Air"},
                        "operating_carrier_flight_number": "TA100",
                        "passengers": [
                            {
                                "cabin_class": "economy",
                                "fare_brand_name": "Basic",
                                "baggages": [
                                    {"type": "checked", "quantity": 1}
                                ],
                            }
                        ],
                    }
                ]
            }
        ],
    }
    if expires_at is not None:
        offer["expires_at"] = expires_at
    return {"data": {"offers": [offer]}}


def provider_settings(
    *,
    duffel: str | None = None,
    travelpayouts: str | None = None,
    jwt_secret: str | None = None,
) -> Settings:
    return Settings(
        duffel_access_token=SecretStr(duffel) if duffel else None,
        travelpayouts_token=(
            SecretStr(travelpayouts) if travelpayouts else None
        ),
        TRAVELCORE_JWT_SECRET_KEY=(
            SecretStr(jwt_secret) if jwt_secret else None
        ),
    )


def make_service(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    duffel: str | None = None,
    travelpayouts: str | None = None,
    jwt_secret: str | None = None,
) -> FlightService:
    return FlightService(
        configuration=provider_settings(
            duffel=duffel,
            travelpayouts=travelpayouts,
            jwt_secret=jwt_secret,
        ),
        transport=httpx.MockTransport(handler),
    )


def test_flight_search_request_validation() -> None:
    request = search_request(return_date=(date.today() + timedelta(days=40)).isoformat())
    assert request.origin == "LHR"
    assert request.destination == "JFK"
    with pytest.raises(ValidationError):
        search_request(origin="London")
    with pytest.raises(ValidationError):
        search_request(
            departure_date=(date.today() - timedelta(days=1)).isoformat()
        )
    with pytest.raises(ValidationError):
        search_request(
            return_date=(date.today() + timedelta(days=20)).isoformat(),
            infants=2,
        )


@pytest.mark.anyio
async def test_duffel_search_normalizes_total_and_segments() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/air/offer_requests"
        assert request.headers["Authorization"] == "Bearer duffel_test_mock-secret"
        body = json.loads(request.content)
        assert len(body["data"]["passengers"]) == 2
        return httpx.Response(200, json=duffel_response())

    response = await make_service(
        handler, duffel="duffel_test_mock-secret"
    ).search(
        search_request(adults=2)
    )
    assert response.providers[0].status == "success"
    assert response.offers[0].total_price == 320
    assert response.offers[0].price_scope == "all_passengers"
    assert response.offers[0].itineraries[0].duration_minutes == 480
    assert response.offers[0].flight_numbers == ["TA100"]
    assert response.offers[0].fare_brand == "Basic"
    assert response.offers[0].is_test is True
    assert response.offers[0].passenger_count == 2


@pytest.mark.anyio
async def test_search_issues_signed_selection_token_for_booking() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=duffel_response())

    service = make_service(
        handler,
        duffel="duffel_test_mock-secret",
        jwt_secret="flight-selection-signing-secret",
    )
    response = await service.search(search_request())
    offer = response.offers[0]
    assert offer.selection_token is not None
    saved_offer = service.resolve_selection_token(offer.selection_token)
    assert saved_offer.offer_id == offer.offer_id
    assert saved_offer.total_price == offer.total_price
    assert saved_offer.passenger_count == 1
    token_parts = offer.selection_token.split(".")
    changed_payload = (
        "A" if token_parts[1][0] != "A" else "B"
    ) + token_parts[1][1:]
    with pytest.raises(ValueError, match="Invalid or expired"):
        service.resolve_selection_token(
            f"{token_parts[0]}.{changed_payload}.{token_parts[2]}"
        )


def test_flight_offer_rejects_invalid_price_and_currency() -> None:
    base_offer = {
        "provider": "duffel",
        "offer_id": "off_1",
        "currency": "USD",
        "total_price": "100.00",
        "price_scope": "all_passengers",
        "passenger_count": 1,
        "received_at": "2026-10-17T10:00:00Z",
        "price_check_status": "not_checked",
    }
    assert FlightOffer.model_validate(base_offer).currency == "USD"
    with pytest.raises(ValidationError):
        FlightOffer.model_validate({**base_offer, "total_price": "0.00"})
    with pytest.raises(ValidationError):
        FlightOffer.model_validate({**base_offer, "currency": "US1"})


def test_cached_price_identity_remains_stable_when_price_changes() -> None:
    request = search_request(provider="travelpayouts")
    cached_offer = {
        "depart_date": request.departure_date.isoformat(),
        "value": 120,
        "airline": "XX",
        "flight_number": 123,
        "number_of_changes": 0,
    }
    first = FlightService._normalize_travelpayouts_offer(
        cached_offer, request, "USD"
    )
    changed = FlightService._normalize_travelpayouts_offer(
        {**cached_offer, "value": 140}, request, "USD"
    )
    assert first is not None
    assert changed is not None
    assert first.offer_id == changed.offer_id
    assert first.total_price != changed.total_price


@pytest.mark.anyio
async def test_duffel_expired_offer_and_server_side_result_filters() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=duffel_response(expires_at="2020-01-01T00:00:00Z"),
        )

    service = make_service(handler, duffel="duffel_test_mock-secret")
    result = await service.search(search_request())
    assert result.offers[0].price_check_status == "expired"

    too_expensive = await service.search(
        search_request(max_price="100.00")
    )
    assert too_expensive.offers == []
    short_only = await service.search(
        search_request(max_duration_minutes=300)
    )
    assert short_only.offers == []


@pytest.mark.anyio
async def test_search_merges_provider_results_and_marks_cached_price() -> None:
    departure = date.today() + timedelta(days=30)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.duffel.com":
            return httpx.Response(200, json=duffel_response())
        assert request.url.path == "/v2/prices/latest"
        assert request.headers["x-access-token"] == "test-travelpayouts-secret"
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
                        "number_of_changes": 0,
                        "actual": False,
                        "found_at": "2026-10-01T12:00:00Z",
                    }
                ],
            },
        )

    response = await make_service(
        handler,
        duffel="test-duffel-secret",
        travelpayouts="test-travelpayouts-secret",
    ).search(
        search_request(
            provider=FlightProvider.ALL,
            departure_date=departure.isoformat(),
        )
    )
    assert {offer.provider for offer in response.offers} == {
        "duffel",
        "travelpayouts",
    }
    cached = next(offer for offer in response.offers if offer.provider == "travelpayouts")
    assert cached.total_price == 200
    assert cached.price_scope == "single_adult"
    assert cached.is_cached is True
    assert cached.price_check_status == "stale"
    assert any("not actual" in warning for warning in cached.warnings)
    assert cached.received_at > cached.source_found_at


@pytest.mark.anyio
async def test_empty_and_partial_provider_results_are_distinguished() -> None:
    def empty_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": {"offers": []}})

    response = await make_service(empty_handler, duffel="test-token").search(
        search_request()
    )
    assert response.offers == []
    assert response.providers[0].status == "no_results"

    def partial_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": {"offers": [{}]}})

    partial = await make_service(partial_handler, duffel="test-token").search(
        search_request()
    )
    assert partial.offers == []
    assert partial.providers[0].status == "partial"
    assert partial.providers[0].message

    def both_empty(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.duffel.com":
            return httpx.Response(200, json={"data": {"offers": []}})
        return httpx.Response(
            200,
            json={
                "success": True,
                "currency": "USD",
                "data": [],
            },
        )

    both = await make_service(
        both_empty,
        duffel="test-duffel",
        travelpayouts="test-travelpayouts",
    ).search(search_request(provider="all"))
    assert both.offers == []
    assert [provider.status for provider in both.providers] == [
        "no_results",
        "no_results",
    ]


@pytest.mark.anyio
async def test_one_provider_failure_does_not_hide_other_results() -> None:
    departure = date.today() + timedelta(days=30)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.duffel.com":
            return httpx.Response(503, json={"error": "private upstream detail"})
        return httpx.Response(
            200,
            json={
                "success": True,
                "currency": "USD",
                "data": [
                    {
                        "value": 100,
                        "depart_date": departure.isoformat(),
                        "number_of_changes": 1,
                    }
                ],
            },
        )

    response = await make_service(
        handler,
        duffel="test-token",
        travelpayouts="test-token-2",
    ).search(
        search_request(provider="all", departure_date=departure.isoformat())
    )
    assert len(response.offers) == 1
    assert response.providers[0].status == "unavailable"
    assert response.providers[1].status == "success"
    assert "private upstream detail" not in str(response.model_dump())


@pytest.mark.anyio
async def test_auth_timeout_and_invalid_json_are_safe(caplog: pytest.LogCaptureFixture) -> None:
    def unauthorized(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="secret-bearing provider response")

    response = await make_service(
        unauthorized, duffel="private-token-value"
    ).search(search_request())
    assert response.providers[0].status == "unauthorized"
    assert "private-token-value" not in str(response.model_dump())
    assert "secret-bearing provider response" not in str(response.model_dump())
    assert "private-token-value" not in caplog.text

    calls = 0

    def timeout(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("private request data")

    timed_out = await make_service(timeout, duffel="test-token").search(
        search_request()
    )
    assert calls == 2
    assert timed_out.providers[0].status == "unavailable"
    assert "private request data" not in str(timed_out.model_dump())

    def invalid_json(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    invalid = await make_service(invalid_json, duffel="test-token").search(
        search_request()
    )
    assert invalid.providers[0].status == "invalid_response"


@pytest.mark.anyio
async def test_travelpayouts_does_not_claim_multi_passenger_or_recheck_support() -> None:
    def unexpected_call(_: httpx.Request) -> httpx.Response:
        raise AssertionError("Unsupported request must not reach provider")

    service = make_service(
        unexpected_call, travelpayouts="test-travelpayouts-secret"
    )
    response = await service.search(
        search_request(provider="travelpayouts", adults=2)
    )
    assert response.providers[0].status == "unsupported_parameters"
    checked = await service.recheck_price("travelpayouts", "cached-any-id")
    assert checked.status == "unsupported"


def create_api_app() -> FastAPI:
    app = FastAPI()
    app.include_router(flights_router)

    def current_user(token: str = Depends(oauth2_scheme)) -> SimpleNamespace:
        if token != "valid-test-token":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )
        return SimpleNamespace(role=UserRole.MANAGER)

    app.dependency_overrides[get_current_user] = current_user
    return app


def test_flight_routes_require_existing_role_authentication() -> None:
    with TestClient(create_api_app()) as client:
        assert client.get("/flights/providers").status_code == 401
        response = client.get(
            "/flights/providers",
            headers={"Authorization": "Bearer valid-test-token"},
        )
        assert response.status_code == 200
        assert response.json()["providers"][0]["price_recheck_supported"] is False


def test_flight_search_route_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_results(
        self: FlightService, request: FlightSearchRequest
    ):
        from app.schemas.flight_schema import (
            FlightSearchResponse,
            ProviderSearchStatus,
        )

        return FlightSearchResponse(
            offers=[],
            providers=[
                ProviderSearchStatus(
                    provider="duffel", status="no_results", result_count=0
                )
            ],
        )

    monkeypatch.setattr(FlightService, "search", no_results)
    with TestClient(create_api_app()) as client:
        payload = {
            "origin": "LHR",
            "destination": "JFK",
            "departure_date": (date.today() + timedelta(days=30)).isoformat(),
            "provider": "duffel",
        }
        assert client.post("/flights/search", json=payload).status_code == 401
        response = client.post(
            "/flights/search",
            headers={"Authorization": "Bearer valid-test-token"},
            json=payload,
        )
        assert response.status_code == 200
        assert response.json()["providers"][0]["status"] == "no_results"


def test_flight_search_route_returns_422_for_unsupported_provider_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unsupported(
        self: FlightService, request: FlightSearchRequest
    ):
        from app.schemas.flight_schema import (
            FlightSearchResponse,
            ProviderSearchStatus,
        )

        return FlightSearchResponse(
            offers=[],
            providers=[
                ProviderSearchStatus(
                    provider="travelpayouts",
                    status="unsupported_parameters",
                    message="Unsupported passenger mix.",
                )
            ],
        )

    monkeypatch.setattr(FlightService, "search", unsupported)
    with TestClient(create_api_app()) as client:
        response = client.post(
            "/flights/search",
            headers={"Authorization": "Bearer valid-test-token"},
            json={
                "origin": "LHR",
                "destination": "JFK",
                "departure_date": (date.today() + timedelta(days=30)).isoformat(),
                "provider": "travelpayouts",
                "adults": 2,
            },
        )
        assert response.status_code == 422
        assert response.json()["detail"]["providers"][0]["status"] == "unsupported_parameters"
