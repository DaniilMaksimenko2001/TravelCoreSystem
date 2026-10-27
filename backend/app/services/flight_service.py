import asyncio
import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from jose import JWTError, jwt
from pydantic import SecretStr

from app.core.settings import Settings, settings
from app.schemas.flight_schema import (
    FlightItinerary,
    FlightOffer,
    FlightSearchRequest,
    FlightSearchResponse,
    ProviderConfiguration,
    ProviderSearchStatus,
    ProviderStatusResponse,
)


logger = logging.getLogger(__name__)
TRAVELPAYOUTS_PRICES_URL = "https://api.travelpayouts.com/v2/prices/latest"
CABIN_TO_TRIP_CLASS = {"economy": 0, "business": 1, "first": 2}
TRIP_CLASS_TO_CABIN = {v: k for k, v in CABIN_TO_TRIP_CLASS.items()}


class FlightProviderError(Exception):
    def __init__(self, status: str, message: str) -> None:
        self.status = status
        self.message = message
        super().__init__(message)


def _secret_value(value: SecretStr | str | None) -> str | None:
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    return value or None


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _as_decimal(value: Any) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed > 0 else None


def _code(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().upper()
    return value or None


class FlightService:
    def __init__(
        self,
        configuration: Settings = settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.configuration = configuration
        self.travelpayouts_token = _secret_value(configuration.travelpayouts_token)
        self.transport = transport

    def provider_status(self) -> ProviderStatusResponse:
        return ProviderStatusResponse(
            providers=[ProviderConfiguration(configured=bool(self.travelpayouts_token))]
        )

    async def search(self, request: FlightSearchRequest) -> FlightSearchResponse:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0),
            transport=self.transport,
        ) as client:
            offers, status = await self._search_travelpayouts_safe(request, client)

        offers = offers[: request.limit]
        for offer in offers:
            offer.is_test = bool(getattr(self.configuration, "flights_test_mode", False))
            offer.selection_token = self._create_selection_token(offer)
        return FlightSearchResponse(offers=offers, providers=[status])

    # --- selection token (для добавления рейса в бронь) ---

    def _create_selection_token(self, offer: FlightOffer) -> str | None:
        secret = _secret_value(self.configuration.jwt_secret_key)
        if secret is None:
            return None
        payload = {
            "purpose": "flight-offer-selection",
            "offer": offer.model_dump(mode="json", exclude={"selection_token"}),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        }
        return jwt.encode(payload, secret, algorithm=self.configuration.jwt_algorithm)

    def resolve_selection_token(self, token: str) -> FlightOffer:
        secret = _secret_value(self.configuration.jwt_secret_key)
        if secret is None:
            raise ValueError("Flight offer selection is unavailable")
        if not token or len(token) > 20000:
            raise ValueError("Invalid flight offer selection token")
        try:
            payload = jwt.decode(
                token, secret, algorithms=[self.configuration.jwt_algorithm]
            )
            if payload.get("purpose") != "flight-offer-selection":
                raise ValueError("Invalid flight offer selection token")
            offer = FlightOffer.model_validate(payload["offer"])
        except (JWTError, KeyError, TypeError) as exc:
            raise ValueError("Invalid or expired flight offer selection token") from exc
        offer.selection_token = None
        return offer

    # --- Travelpayouts ---

    async def _search_travelpayouts_safe(
        self, request: FlightSearchRequest, client: httpx.AsyncClient
    ) -> tuple[list[FlightOffer], ProviderSearchStatus]:
        try:
            if not self.travelpayouts_token:
                raise FlightProviderError(
                    "not_configured", "Travelpayouts credentials are not configured."
                )
            offers, partial = await self._search_travelpayouts(request, client)
            return offers, ProviderSearchStatus(
                status="partial" if partial else ("success" if offers else "no_results"),
                result_count=len(offers),
                message=(
                    "Some provider results had incomplete data and were omitted."
                    if partial
                    else None
                ),
            )
        except FlightProviderError as exc:
            logger.warning("Travelpayouts request failed: category=%s", exc.status)
            return [], ProviderSearchStatus(status=exc.status, message=exc.message)
        except Exception:
            logger.warning("Travelpayouts response could not be processed")
            return [], ProviderSearchStatus(
                status="invalid_response",
                message="The provider returned an unexpected response.",
            )

    async def _search_travelpayouts(
        self, request: FlightSearchRequest, client: httpx.AsyncClient
    ) -> tuple[list[FlightOffer], bool]:
        params: dict[str, str | int] = {
            "origin": request.origin,
            "destination": request.destination,
            "beginning_of_period": request.departure_date.replace(day=1).isoformat(),
            "period_type": "month",
            "one_way": str(request.return_date is None).lower(),
            "sorting": "price",
            "currency": request.currency.lower(),
            "page": 1,
            "limit": 1000,
            "show_to_affiliates": "true",
            "trip_class": CABIN_TO_TRIP_CLASS[request.cabin_class],
        }
        body = await self._request_json(
            client,
            "GET",
            TRAVELPAYOUTS_PRICES_URL,
            params=params,
            headers={
                "Accept": "application/json",
                "x-access-token": self.travelpayouts_token or "",
            },
        )
        if body.get("success") is False:
            raise FlightProviderError(
                "unavailable", "Travelpayouts did not complete the search."
            )
        data = body.get("data")
        if isinstance(data, list):
            raw_offers = data
        elif isinstance(data, dict):
            raw_offers = [
                value
                for values in data.values()
                for value in (values.values() if isinstance(values, dict) else values)
                if isinstance(value, dict)
            ]
        else:
            raise FlightProviderError(
                "invalid_response", "Travelpayouts returned an unexpected offer list."
            )

        offers: list[FlightOffer] = []
        partial = len(raw_offers) >= 1000
        response_currency = _code(body.get("currency")) or request.currency
        for raw in raw_offers[:1000]:
            try:
                normalized = self._normalize_offer(raw, request, response_currency)
                if normalized:
                    offers.append(normalized)
            except (TypeError, ValueError, KeyError):
                partial = True
        return offers, partial

    @staticmethod
    def _normalize_offer(
        raw: Any, request: FlightSearchRequest, currency: str
    ) -> FlightOffer | None:
        if not isinstance(raw, dict):
            raise ValueError("Offer must be an object")
        amount = _as_decimal(raw.get("value"))
        departure_date = _parse_date(raw.get("depart_date"))
        return_date = _parse_date(raw.get("return_date"))
        if amount is None or departure_date is None:
            raise ValueError("Cached offer is missing price or departure date")
        if departure_date != request.departure_date:
            return None
        if request.return_date is not None and return_date != request.return_date:
            return None
        if request.return_date is None and return_date is not None:
            return None

        unit_price = amount
        passengers = request.passenger_count
        total = (unit_price * passengers).quantize(Decimal("0.01"))

        transfers = raw.get("number_of_changes")
        transfers = transfers if isinstance(transfers, int) and transfers >= 0 else None
        carrier = _code(raw.get("airline"))
        flight_number = (
            f"{carrier}{raw['flight_number']}"
            if carrier and raw.get("flight_number") is not None
            else None
        )
        origin = _code(raw.get("origin")) or request.origin
        destination = _code(raw.get("destination")) or request.destination

        itineraries = [
            FlightItinerary(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                stops=transfers,
            )
        ]
        if request.return_date is not None and return_date is not None:
            itineraries.append(
                FlightItinerary(
                    origin=destination,
                    destination=origin,
                    departure_date=return_date,
                )
            )

        identity = json.dumps(
            {
                "origin": request.origin,
                "destination": request.destination,
                "departure": departure_date.isoformat(),
                "return": return_date.isoformat() if return_date else None,
                "carrier": carrier,
                "flight_number": raw.get("flight_number"),
                "transfers": transfers,
                "currency": currency,
            },
            sort_keys=True,
        )
        generated_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        warnings = [
            "Travelpayouts provides cached route-level prices; current availability, "
            "exact schedule and fare are not confirmed."
        ]
        if passengers > 1:
            warnings.append(
                f"Price is the cached single-adult fare multiplied by {passengers} passengers."
            )
        not_actual = raw.get("actual") is False
        if not_actual:
            warnings.append("Travelpayouts marked this cached price as not actual.")

        return FlightOffer(
            offer_id=f"cached-{generated_id}",
            source_id_is_generated=True,
            itineraries=itineraries,
            carrier=carrier,
            flight_numbers=[flight_number] if flight_number else [],
            cabin_class=TRIP_CLASS_TO_CABIN.get(raw.get("trip_class"), request.cabin_class),
            currency=currency,
            total_price=total,
            price_per_passenger=unit_price,
            price_scope="all_passengers" if passengers > 1 else "single_adult",
            passenger_count=passengers,
            received_at=datetime.now(timezone.utc),
            source_found_at=_parse_datetime(raw.get("found_at")),
            price_check_status="stale" if not_actual else "unsupported",
            warnings=warnings,
        )

    async def _request_json(
        self, client: httpx.AsyncClient, method: str, url: str, **kwargs: Any
    ) -> dict[str, Any]:
        for attempt in range(2):
            try:
                response = await client.request(method, url, **kwargs)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                raise FlightProviderError(
                    "unavailable", "The flight provider did not respond in time."
                ) from exc
            if response.status_code in {401, 403}:
                raise FlightProviderError(
                    "unauthorized", "The flight provider rejected its credentials."
                )
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                raise FlightProviderError(
                    "unavailable", "The flight provider is temporarily unavailable."
                )
            if response.is_error:
                raise FlightProviderError(
                    "invalid_response", "The flight provider rejected the search request."
                )
            try:
                body = response.json()
            except (json.JSONDecodeError, ValueError) as exc:
                raise FlightProviderError(
                    "invalid_response", "The flight provider returned invalid JSON."
                ) from exc
            if not isinstance(body, dict):
                raise FlightProviderError(
                    "invalid_response", "The flight provider returned an unexpected response."
                )
            return body
        raise FlightProviderError(
            "unavailable", "The flight provider is temporarily unavailable."
        )

    @staticmethod
    def _filter_offers(
        offers: list[FlightOffer], request: FlightSearchRequest
    ) -> list[FlightOffer]:
        filtered: list[FlightOffer] = []
        for offer in offers:
            if request.max_price is not None:
                if offer.currency != request.currency:
                    offer.warnings.append(
                        "Price filter was not applied because the provider currency "
                        "differs from the requested currency."
                    )
                elif offer.total_price > request.max_price:
                    continue
            if request.max_stops is not None:
                stops = [i.stops for i in offer.itineraries if i.stops is not None]
                if stops and max(stops) > request.max_stops:
                    continue
                if not stops:
                    offer.warnings.append(
                        "Stops filter could not be applied: no stop count in cached data."
                    )
            filtered.append(offer)
        return filtered