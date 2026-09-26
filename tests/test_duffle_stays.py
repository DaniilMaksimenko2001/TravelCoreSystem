import httpx

TOKEN = "duffel_test_9JEmwfK_YpFXGYo5hkBIi6rDV9X8mK0YnQ8NuSNtqmq" 
BASE_URL = "https://api.duffel.com"

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Duffel-Version": "v2",
    "Content-Type": "application/json",
}


def search_test_hotels(check_in: str, check_out: str, adults: int = 2, rooms: int = 1):
    payload = {
        "data": {
            "check_in_date": check_in,
            "check_out_date": check_out,
            "rooms": rooms,
            "guests": [{"type": "adult"} for _ in range(adults)],
            "location": {
                "radius": 2,
                "geographic_coordinates": {
                    "latitude": -24.38,
                    "longitude": -128.32,
                },
            },
        }
    }
    response = httpx.post(f"{BASE_URL}/stays/search", headers=HEADERS, json=payload, timeout=30)
    if response.status_code != 200:
        print(f"Статус: {response.status_code}")
        print(f"Тело ответа: {response.text}")
    response.raise_for_status()
    return response.json()

if __name__ == "__main__":
    result = search_test_hotels(check_in="2026-11-10", check_out="2026-11-15")
    for hotel in result["data"].get("results", []):
        name = hotel["accommodation"]["name"]
        price = hotel.get("cheapest_rate_total_amount")
        currency = hotel.get("cheapest_rate_currency")
        print(f"{name} — от {price} {currency}")