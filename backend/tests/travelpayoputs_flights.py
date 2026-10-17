import os
import sys
from datetime import datetime
from decimal import Decimal

import httpx

TOKEN = os.environ.get("TRAVELPAYOUTS_TOKEN")

URL = "https://api.travelpayouts.com/v2/prices/latest"

# --- параметры поиска ---
ORIGIN = "MOW"
DESTINATION = "LED"
PERIOD = "2026-12"      # месяц "2026-12" или конкретный день "2026-12-15"
TOP = 10


def fetch_cheapest(origin, destination, period, currency="rub", limit=10):
    if not TOKEN:
        raise RuntimeError("Set TRAVELPAYOUTS_TOKEN in the environment before running this script.")
    period_start = datetime.strptime(period[:7], "%Y-%m").date().replace(day=1)
    params = {
        "origin": origin,
        "destination": destination,
        "beginning_of_period": period_start.isoformat(),
        "period_type": "month",
        "one_way": "true",
        "sorting": "price",
        "currency": currency,
        "limit": limit,
        "page": 1,
        "show_to_affiliates": "true",
        "trip_class": 0,
    }
    r = httpx.get(
        URL,
        params=params,
        headers={"x-access-token": TOKEN},
        timeout=15,
    )
    r.raise_for_status()
    body = r.json()
    offers = sorted(
        body.get("data", []),
        key=lambda offer: Decimal(str(offer.get("value", "Infinity"))),
    )
    if len(period) == 10:
        offers = [
            offer for offer in offers if offer.get("depart_date") == period
        ]
    return offers, body.get("currency", currency).upper()


def print_offers(offers, currency):
    header = f"{'№':>2}  {'Дата вылета':<12}  {'Пересадки':<10}  {'Цена':>12}"
    line = "-" * len(header)
    print(line)
    print(header)
    print(line)
    for i, o in enumerate(offers, 1):
        transfers = o.get("number_of_changes")
        transfers = "не указано" if transfers is None else str(transfers)
        price = f"{o.get('value', 0):,}".replace(",", " ") + f" {currency}"
        mark = " ★" if i == 1 else ""
        print(f"{i:>2}  {o.get('depart_date', '—'):<12}  "
              f"{transfers:<10}  {price:>12}{mark}")
    print(line)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # чтобы кириллица и ★ работали в PowerShell
    try:
        offers, currency = fetch_cheapest(
            ORIGIN, DESTINATION, PERIOD, limit=TOP
        )
        title = f"Самые дешёвые билеты {ORIGIN} → {DESTINATION}, {PERIOD}"
        print(f"\n✈  {title}")

        if not offers:
            print("\nПредложений не найдено. Попробуйте другой месяц или маршрут.")
        else:
            print(f"   найдено: {len(offers)}\n")
            print_offers(offers, currency)
            print("\nЦены Travelpayouts кэшированные; расписание и текущая доступность не подтверждены.")

    except httpx.HTTPStatusError as e:
        print(f"Ошибка API: {e.response.status_code}")
    except Exception as e:
        print(f"Что-то пошло не так: {type(e).__name__}")