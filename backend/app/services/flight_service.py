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
    FlightPriceCheckResponse,
    FlightSearchRequest,
    FlightSearchResponse,
    FlightSegment,
    ProviderConfiguration,
    ProviderSearchStatus,
    ProviderStatusResponse,
)


logger = logging.getLogger(__name__)
DUFFEL_BASE_URL = "https://api.duffel.com"
TRAVELPAYOUTS_PRICES_URL = (
    "https://api.travelpayouts.com/v2/prices/latest"
)
SUPPORTED_SEARCH_STATUSES = {"success", "no_results", "partial"}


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
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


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
    return parsed if parsed.is_finite() and parsed >= 0 else None


def _code(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().upper()
    return value or None


def _expired(expires_at: datetime | None) -> bool:
    return expires_at is not None and expires_at <= datetime.now(timezone.utc)


def _duration_minutes(departure: datetime | None, arrival: datetime | None) -> int | None:
    if departure is None or arrival is None or arrival < departure:
        return None
    return int((arrival - departure).total_seconds() // 60)


class FlightService:
    def __init__(
        self,
        configuration: Settings = settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.configuration = configuration
        self.duffel_token = _secret_value(configuration.duffel_access_token)
        self.travelpayouts_token = _secret_value(configuration.travelpayouts_token)
        self.transport = transport

    def provider_status(self) -> ProviderStatusResponse:
        return ProviderStatusResponse(
            providers=[
                ProviderConfiguration(
                    provider="duffel",
                    configured=bool(self.duffel_token),
                    cached_results=False,
                    price_recheck_supported=False,
                ),
                ProviderConfiguration(
                    provider="travelpayouts",
                    configured=bool(self.travelpayouts_token),
                    cached_results=True,
                    price_recheck_supported=False,
                ),
            ]
        )

    async def search(self, request: FlightSearchRequest) -> FlightSearchResponse:
        providers = (
            ("duffel", "travelpayouts")
            if request.provider == "all"
            else (request.provider.value,)
        )
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0),
            transport=self.transport,
        ) as client:
            results = await asyncio.gather(
                *(
                    self._search_provider(provider, request, client)
                    for provider in providers
                )
            )

        offers: list[FlightOffer] = []
        statuses: list[ProviderSearchStatus] = []
        for provider_offers, provider_status in results:
            offers.extend(provider_offers)
            statuses.append(provider_status)

        offers = self._filter_offers(offers, request)
        response_warnings: list[str] = []
        if len({offer.currency for offer in offers}) > 1:
            response_warnings.append(
                "Prices in different currencies are not converted; sorting is grouped by currency."
            )
        if request.sort_by == "duration" and any(
            not any(
                itinerary.duration_minutes is not None
                for itinerary in offer.itineraries
            )
            for offer in offers
        ):
            response_warnings.append(
                "Some providers did not return duration; those offers cannot be ranked by duration."
            )
        offers.sort(key=lambda offer: self._sort_key(offer, request))
        offers = offers[: request.limit]
        for offer in offers:
            offer.selection_token = self._create_selection_token(offer)
        return FlightSearchResponse(
            offers=offers,
            providers=statuses,
            warnings=response_warnings,
        )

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
                token,
                secret,
                algorithms=[self.configuration.jwt_algorithm],
            )
            if payload.get("purpose") != "flight-offer-selection":
                raise ValueError("Invalid flight offer selection token")
            offer = FlightOffer.model_validate(payload["offer"])
        except (JWTError, KeyError, TypeError) as exc:
            raise ValueError("Invalid or expired flight offer selection token") from exc
        offer.selection_token = None
        return offer

    async def _search_provider(
        self,
        provider: str,
        request: FlightSearchRequest,
        client: httpx.AsyncClient,
    ) -> tuple[list[FlightOffer], ProviderSearchStatus]:
        try:
            if provider == "duffel":
                if not self.duffel_token:
                    raise FlightProviderError(
                        "not_configured", "Duffel credentials are not configured."
                    )
                offers, partial = await self._search_duffel(request, client)
            else:
                if not self.travelpayouts_token:
                    raise FlightProviderError(
                        "not_configured",
                        "Travelpayouts credentials are not configured.",
                    )
                if (
                    request.adults != 1
                    or request.children
                    or request.infants
                    or request.cabin_class not in {"economy", "business", "first"}
                ):
                    raise FlightProviderError(
                        "unsupported_parameters",
                        "Travelpayouts cached prices support one adult and economy, business, or first class only.",
                    )
                offers, partial = await self._search_travelpayouts(request, client)
            return offers, ProviderSearchStatus(
                provider=provider,
                status="partial" if partial else ("success" if offers else "no_results"),
                result_count=len(offers),
                message=(
                    "Some provider results had incomplete data and were omitted."
                    if partial
                    else None
                ),
            )
        except FlightProviderError as exc:
            logger.warning(
                "Flight provider request failed: provider=%s category=%s",
                provider,
                exc.status,
            )
            return [], ProviderSearchStatus(
                provider=provider,
                status=exc.status,
                message=exc.message,
            )
        except Exception:
            logger.warning(
                "Flight provider response could not be processed: provider=%s",
                provider,
            )
            return [], ProviderSearchStatus(
                provider=provider,
                status="invalid_response",
                message="The provider returned an unexpected response.",
            )

    async def _search_duffel(
        self, request: FlightSearchRequest, client: httpx.AsyncClient
    ) -> tuple[list[FlightOffer], bool]:
        slices: list[dict[str, str]] = [
            {
                "origin": request.origin,
                "destination": request.destination,
                "departure_date": request.departure_date.isoformat(),
            }
        ]
        if request.return_date is not None:
            slices.append(
                {
                    "origin": request.destination,
                    "destination": request.origin,
                    "departure_date": request.return_date.isoformat(),
                }
            )
        passengers = (
            [{"type": "adult"}] * request.adults
            + [{"type": "child"}] * request.children
            + [{"type": "infant_without_seat"}] * request.infants
        )
        body = await self._request_json(
            client,
            "POST",
            f"{DUFFEL_BASE_URL}/air/offer_requests",
            headers={
                "Authorization": f"Bearer {self.duffel_token}",
                "Duffel-Version": "v2",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            params={"return_offers": "true"},
            json={
                "data": {
                    "slices": slices,
                    "passengers": passengers,
                    "cabin_class": request.cabin_class,
                }
            },
        )
        data = body.get("data")
        raw_offers = data.get("offers") if isinstance(data, dict) else None
        if not isinstance(raw_offers, list):
            raise FlightProviderError(
                "invalid_response", "Duffel returned an unexpected offer list."
            )
        parsed_offers: list[FlightOffer] = []
        partial = len(raw_offers) >= 1000
        for raw_offer in raw_offers[:1000]:
            try:
                parsed_offers.append(
                    self._normalize_duffel_offer(raw_offer, request)
                )
            except (TypeError, ValueError, KeyError):
                partial = True
        return parsed_offers, partial

    def _normalize_duffel_offer(
        self, raw: Any, request: FlightSearchRequest
    ) -> FlightOffer:
        if not isinstance(raw, dict):
            raise ValueError("Offer must be an object")
        offer_id = raw.get("id")
        amount = _as_decimal(raw.get("total_amount"))
        currency = _code(raw.get("total_currency"))
        raw_slices = raw.get("slices")
        if not isinstance(offer_id, str) or amount is None or not currency:
            raise ValueError("Offer is missing its identity or total price")
        if not isinstance(raw_slices, list) or not raw_slices:
            raise ValueError("Offer is missing slices")

        itineraries: list[FlightItinerary] = []
        carriers: list[str] = []
        flight_numbers: list[str] = []
        cabin_classes: list[str] = []
        fare_brands: list[str] = []
        for raw_slice in raw_slices:
            raw_segments = raw_slice.get("segments") if isinstance(raw_slice, dict) else None
            if not isinstance(raw_segments, list) or not raw_segments:
                raise ValueError("Offer slice is missing segments")
            segments: list[FlightSegment] = []
            for raw_segment in raw_segments:
                if not isinstance(raw_segment, dict):
                    raise ValueError("Segment must be an object")
                origin = raw_segment.get("origin") or {}
                destination = raw_segment.get("destination") or {}
                carrier_data = (
                    raw_segment.get("operating_carrier")
                    or raw_segment.get("marketing_carrier")
                    or {}
                )
                carrier = carrier_data.get("name") if isinstance(carrier_data, dict) else None
                flight_number = (
                    raw_segment.get("operating_carrier_flight_number")
                    or raw_segment.get("marketing_carrier_flight_number")
                )
                passenger_segments = raw_segment.get("passengers") or []
                cabin = next(
                    (
                        passenger.get("cabin_class")
                        for passenger in passenger_segments
                        if isinstance(passenger, dict) and passenger.get("cabin_class")
                    ),
                    None,
                )
                fare_brand = next(
                    (
                        passenger.get("fare_brand_name")
                        for passenger in passenger_segments
                        if isinstance(passenger, dict)
                        and passenger.get("fare_brand_name")
                    ),
                    None,
                )
                baggage = []
                for passenger in passenger_segments:
                    if not isinstance(passenger, dict):
                        continue
                    for item in passenger.get("baggages", []):
                        if not isinstance(item, dict) or not item.get("type"):
                            continue
                        description = f"{item['type']} baggage"
                        if item.get("quantity") is not None:
                            description += f" x{item['quantity']}"
                        baggage.append(description)
                if carrier and carrier not in carriers:
                    carriers.append(carrier)
                if flight_number:
                    flight_numbers.append(str(flight_number))
                if cabin and cabin not in cabin_classes:
                    cabin_classes.append(str(cabin))
                if fare_brand and str(fare_brand) not in fare_brands:
                    fare_brands.append(str(fare_brand))
                segments.append(
                    FlightSegment(
                        origin=_code(origin.get("iata_code")) if isinstance(origin, dict) else None,
                        destination=_code(destination.get("iata_code")) if isinstance(destination, dict) else None,
                        departure_at=_parse_datetime(raw_segment.get("departing_at")),
                        arrival_at=_parse_datetime(raw_segment.get("arriving_at")),
                        carrier=carrier,
                        flight_number=str(flight_number) if flight_number else None,
                        cabin_class=cabin,
                        baggage=baggage,
                    )
                )
            first, last = segments[0], segments[-1]
            itineraries.append(
                FlightItinerary(
                    origin=first.origin,
                    destination=last.destination,
                    departure_at=first.departure_at,
                    arrival_at=last.arrival_at,
                    duration_minutes=_duration_minutes(
                        first.departure_at, last.arrival_at
                    ),
                    stops=max(0, len(segments) - 1),
                    segments=segments,
                )
            )
        expires_at = _parse_datetime(raw.get("expires_at"))
        owner = raw.get("owner")
        if not carriers and isinstance(owner, dict) and owner.get("name"):
            carriers.append(str(owner["name"]))
        warnings = []
        if currency != request.currency:
            warnings.append(
                "Duffel returns provider-selected currencies; the requested currency was not applied."
            )
        return FlightOffer(
            provider="duffel",
            offer_id=offer_id,
            itineraries=itineraries,
            carrier=", ".join(carriers) if carriers else None,
            flight_numbers=flight_numbers,
            fare_brand=", ".join(fare_brands) if fare_brands else None,
            cabin_class=", ".join(cabin_classes) if cabin_classes else request.cabin_class,
            currency=currency,
            total_price=amount,
            price_scope="all_passengers",
            passenger_count=(
                request.adults + request.children + request.infants
            ),
            received_at=datetime.now(timezone.utc),
            expires_at=expires_at,
            is_test=bool(self.duffel_token and self.duffel_token.startswith("duffel_test_")),
            price_check_status="expired" if _expired(expires_at) else "not_checked",
            warnings=warnings
            + (
                ["The flight price and availability have not been rechecked."]
                if not _expired(expires_at)
                else []
            ),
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
            "trip_class": {
                "economy": 0,
                "business": 1,
                "first": 2,
            }[request.cabin_class],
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
                for value in (
                    values.values() if isinstance(values, dict) else values
                )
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
                normalized = self._normalize_travelpayouts_offer(
                    raw, request, response_currency
                )
                if normalized:
                    offers.append(normalized)
            except (TypeError, ValueError, KeyError):
                partial = True
        return offers, partial

    @staticmethod
    def _normalize_travelpayouts_offer(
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
        transfers = raw.get("number_of_changes")
        transfers = transfers if isinstance(transfers, int) and transfers >= 0 else None
        carrier = _code(raw.get("airline"))
        flight_number = (
            f"{carrier}{raw['flight_number']}"
            if carrier and raw.get("flight_number") is not None
            else None
        )
        provider_origin = _code(raw.get("origin")) or request.origin
        provider_destination = _code(raw.get("destination")) or request.destination
        itineraries = [
            FlightItinerary(
                origin=provider_origin,
                destination=provider_destination,
                departure_date=departure_date,
                stops=transfers,
                segments=[],
            )
        ]
        if request.return_date is not None and return_date is not None:
            itineraries.append(
                FlightItinerary(
                    origin=provider_destination,
                    destination=provider_origin,
                    departure_date=return_date,
                    stops=None,
                    segments=[],
                )
            )
        found_at = _parse_datetime(raw.get("found_at"))
        trip_class = raw.get("trip_class")
        cabin_class = {
            0: "economy",
            1: "business",
            2: "first",
        }.get(trip_class, request.cabin_class)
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
            "Travelpayouts provides cached route-level prices; current availability, exact airport routing, schedule, and fare are not confirmed."
        ]
        if raw.get("actual") is False:
            warnings.append("Travelpayouts marked this cached price as not actual.")
        return FlightOffer(
            provider="travelpayouts",
            offer_id=f"cached-{generated_id}",
            source_id_is_generated=True,
            itineraries=itineraries,
            carrier=carrier,
            flight_numbers=[flight_number] if flight_number else [],
            cabin_class=cabin_class,
            currency=currency,
            total_price=amount,
            price_scope="single_adult",
            passenger_count=1,
            received_at=datetime.now(timezone.utc),
            source_found_at=found_at,
            expires_at=None,
            is_cached=True,
            price_check_status=(
                "stale" if raw.get("actual") is False else "unsupported"
            ),
            warnings=warnings,
        )

    async def _request_json(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        **kwargs: Any,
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
            stops = [
                itinerary.stops
                for itinerary in offer.itineraries
                if itinerary.stops is not None
            ]
            durations = [
                itinerary.duration_minutes
                for itinerary in offer.itineraries
                if itinerary.duration_minutes is not None
            ]
            if request.max_price is not None:
                if offer.currency != request.currency:
                    offer.warnings.append(
                        "Price filter was not applied because the provider currency differs from the requested currency."
                    )
                elif offer.total_price > request.max_price:
                    continue
            if request.max_stops is not None and stops and max(stops) > request.max_stops:
                continue
            if request.max_stops is not None and not stops:
                offer.warnings.append(
                    "Stops filter could not be applied because this provider did not return stop counts."
                )
            if (
                request.max_duration_minutes is not None
                and durations
                and max(durations) > request.max_duration_minutes
            ):
                continue
            if request.max_duration_minutes is not None and not durations:
                offer.warnings.append(
                    "Duration filter could not be applied because this provider did not return duration."
                )
            filtered.append(offer)
        return filtered

    @staticmethod
    def _sort_key(offer: FlightOffer, request: FlightSearchRequest) -> tuple[Any, ...]:
        if request.sort_by == "duration":
            duration = max(
                (
                    itinerary.duration_minutes
                    for itinerary in offer.itineraries
                    if itinerary.duration_minutes is not None
                ),
                default=10**9,
            )
            return duration, offer.currency, offer.total_price
        return (
            offer.currency != request.currency,
            offer.currency,
            offer.total_price,
        )

    async def recheck_price(
        self, provider: str, offer_id: str
    ) -> FlightPriceCheckResponse:
        return FlightPriceCheckResponse(
            provider=provider,
            offer_id=offer_id,
            status="unsupported",
            message=(
                "A current-price check is not available for this provider offer; "
                "run a new search. No booking or purchase was attempted."
            ),
        )
