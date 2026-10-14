import sys
from datetime import datetime

import httpx

TOKEN = "b1cae196ef24091a5c3aa3e52bf35ab8"  # захардкожен только для теста

URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
SITE = "https://www.aviasales.ru"

AIRLINES = {  # при необходимости дополните
    "SU": "Аэрофлот", "DP": "Победа", "S7": "S7 Airlines",
    "U6": "Уральские авиалинии", "FV": "Россия", "UT": "ЮТэйр",
    "N4": "Nordwind", "5N": "Smartavia", "WZ": "Red Wings",
}

# # --- параметры поиска ---
# ORIGIN = "MOW"
# DESTINATION = "LED"
# PERIOD = "2026-12"      # месяц "2026-12" или конкретный день "2026-12-15"
# DIRECT_ONLY = False     # True — только прямые рейсы
# TOP = 10

# --- параметры поиска ---
ORIGIN = "PKC"
DESTINATION = "MOW"
PERIOD = "2026-12"      # месяц или конкретный день, например "2026-12-15"
DIRECT_ONLY = False
TOP = 10

def fetch_cheapest(origin, destination, period, currency="rub", limit=10, direct=False):
    params = {
        "origin": origin,
        "destination": destination,
        "departure_at": period,
        "one_way": "true",
        "direct": str(direct).lower(),
        "sorting": "price",
        "currency": currency,
        "limit": limit,
        "token": TOKEN,
    }
    r = httpx.get(URL, params=params, timeout=15)
    r.raise_for_status()
    body = r.json()
    offers = sorted(body.get("data", []), key=lambda o: o.get("price", 0))
    return offers, body.get("currency", currency).upper()


def fmt_duration(minutes):
    if not minutes:
        return "—"
    return f"{minutes // 60}ч {minutes % 60:02d}м"


def fmt_dt(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return iso or "—"


def print_offers(offers, currency):
    header = f"{'№':>2}  {'Вылет':<16}  {'Рейс':<8}  {'Авиакомпания':<20}  {'Пересадки':<9}  {'В пути':<8}  {'Цена':>12}"
    line = "-" * len(header)
    print(line)
    print(header)
    print(line)
    for i, o in enumerate(offers, 1):
        code = o.get("airline", "")
        flight = f"{code}{o.get('flight_number', '')}"
        transfers = "прямой" if o.get("transfers", 0) == 0 else str(o["transfers"])
        price = f"{o.get('price', 0):,}".replace(",", " ") + f" {currency}"
        mark = " ★" if i == 1 else ""
        print(f"{i:>2}  {fmt_dt(o.get('departure_at')):<16}  {flight:<8}  "
              f"{AIRLINES.get(code, code):<20}  {transfers:<9}  "
              f"{fmt_duration(o.get('duration')):<8}  {price:>12}{mark}")
    print(line)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # чтобы кириллица и ★ работали в PowerShell
    try:
        offers, currency = fetch_cheapest(ORIGIN, DESTINATION, PERIOD,
                                          limit=TOP, direct=DIRECT_ONLY)
        title = f"Самые дешёвые билеты {ORIGIN} → {DESTINATION}, {PERIOD}"
        print(f"\n✈  {title}" + ("  (только прямые)" if DIRECT_ONLY else ""))

        if not offers:
            print("\nПредложений не найдено. Попробуйте другой месяц или маршрут.")
        else:
            print(f"   найдено: {len(offers)}\n")
            print_offers(offers, currency)
            print("\nСсылки на поиск в Aviasales:")
            for i, o in enumerate(offers, 1):
                if o.get("link"):
                    print(f"  {i:>2}. {SITE}{o['link']}")
            print("\nЦены из кэша Aviasales, ориентировочные.")

    except httpx.HTTPStatusError as e:
        print(f"Ошибка API: {e.response.status_code}")
        print(e.response.text)
    except Exception as e:
        print(f"Что-то пошло не так: {e}")