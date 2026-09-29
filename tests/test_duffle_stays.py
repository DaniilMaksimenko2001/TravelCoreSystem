from datetime import date, timedelta
import requests

BASE_URL = "https://api.duffel.com"
TOKEN = "duffel_test_9JEmwfK_YpFXGYo5hkBIi6rDV9X8mK0YnQ8NuSNtqmq" 
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Duffel-Version": "v2",
    "Accept": "application/json",
    "Content-Type": "application/json",
}


def post(path: str, data: dict | None = None) -> dict:
    """POST-запрос к Duffel. Тело оборачивается в {"data": ...}."""
    resp = requests.post(
        f"{BASE_URL}{path}",
        headers=HEADERS,
        json={"data": data or {}},
        timeout=60,
    )
    if not resp.ok:
        raise RuntimeError(f"{resp.status_code} {resp.text}")
    return resp.json()["data"]


def main() -> None:
    check_in = date.today() + timedelta(days=30)
    check_out = check_in + timedelta(days=3)

    # 1. Поиск размещения
    search = post("/stays/search", {
        "rooms": 1,
        "guests": [{"type": "adult"}, {"type": "adult"}],
        "check_in_date": check_in.isoformat(),
        "check_out_date": check_out.isoformat(),
        "location": {
            "radius": 2,
            "geographic_coordinates": {
                "latitude": 51.5071,
                "longitude": -0.1416,
            },
        },
    })
    results = search["results"]
    print(f"Найдено вариантов: {len(results)}")
    if not results:
        print("Ничего не найдено. Попробуйте координаты из раздела Test Hotels.")
        return

    first = results[0]
    print(
        "Отель:", first["accommodation"]["name"],
        "| от", first["cheapest_rate_total_amount"],
        first["cheapest_rate_currency"],
    )

    # 2. Все комнаты и тарифы для выбранного результата
    rates_data = post(
        f"/stays/search_results/{first['id']}/actions/fetch_all_rates"
    )
    rooms = rates_data["accommodation"]["rooms"]
    rate = rooms[0]["rates"][0]
    print("Тариф:", rate["id"], rate["total_amount"], rate["total_currency"])

    # 3. Котировка (проверка, что тариф ещё доступен)
    quote = post("/stays/quotes", {"rate_id": rate["id"]})
    print("Quote ID:", quote["id"])

    # 4. Бронирование (в тестовом режиме реальные деньги не списываются)
    booking = post("/stays/bookings", {
        "quote_id": quote["id"],
        "email": "test@example.com",
        "phone_number": "+442080160509",
        "guests": [
            {
                "given_name": "Amelia",
                "family_name": "Earhart",
                "born_on": "1987-07-24",
            },
        ],
    })
    print("Booking ID:", booking["id"], "| статус:", booking.get("status"))


if __name__ == "__main__":
    main()