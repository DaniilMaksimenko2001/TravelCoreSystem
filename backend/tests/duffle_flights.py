import os

import httpx

TOKEN = os.environ.get("DUFFEL_ACCESS_TOKEN")
BASE_URL = "https://api.duffel.com"

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Duffel-Version": "v2",
    "Accept": "application/json",
    "Content-Type": "application/json",
}


def search_flights(origin: str, destination: str, departure_date: str):
    """Создаём offer_request и получаем список предложений."""
    if not TOKEN:
        raise RuntimeError("Set DUFFEL_ACCESS_TOKEN in the environment before running this script.")
    payload = {
        "data": {
            "slices": [
                {
                    "origin": origin,
                    "destination": destination,
                    "departure_date": departure_date,
                }
            ],
            "passengers": [{"type": "adult"}],
            "cabin_class": "economy",
        }
    }

    response = httpx.post(
        f"{BASE_URL}/air/offer_requests",
        headers=HEADERS,
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


if __name__ == "__main__":
    try:
        result = search_flights("LHR", "JFK", "2026-12-15")
        offers = result["data"]["offers"]

        print(f"Найдено предложений: {len(offers)}\n")
        for offer in offers[:5]:
            airline = offer["owner"]["name"]
            price = offer["total_amount"]
            currency = offer["total_currency"]
            print(f"  {airline}: {price} {currency}")

    except httpx.HTTPStatusError as e:
        print(f"Ошибка API: {e.response.status_code}")
    except Exception as e:
        print(f"Что-то пошло не так: {type(e).__name__}")