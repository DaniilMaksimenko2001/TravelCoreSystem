import requests

BASE_URL = "http://127.0.0.1:8000"
TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIyIiwidXNlcm5hbWUiOiJhZG1pbiIsInJvbGUiOiJhZG1pbiIsImV4cCI6MTc5MDQ0OTY5MH0.JSW17hZERI-JU9l6lMJHM2viMllsbbOnEqE1_Pcd9n0"  # полученный из /auth/login

HEADERS = {
    "accept": "application/json",
    "Authorization": f"Bearer {TOKEN}",
}


def get_clients():
    response = requests.get(f"{BASE_URL}/clients", headers=HEADERS)
    response.raise_for_status()
    return response.json()


if __name__ == "__main__":
    try:
        clients = get_clients()
        print(f"Найдено клиентов: {len(clients)}\n")
        for client in clients:
            print(client)
    except requests.exceptions.HTTPError as e:
        print(f"Ошибка: {e.response.status_code}")
        print(e.response.text)