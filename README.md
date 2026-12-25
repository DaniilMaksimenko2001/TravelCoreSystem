# TravelCoreSystem
## Сервер
### Скрипт установки сервера:
```powershell
git clone https://github.com/DaniilMaksimenko2001/TravelCoreSystem.git
cd .\TravelCoreSystem\
powershell -ExecutionPolicy Bypass -File .\run.ps1
```
## Тестовый доступ

| Роль         | Логин   | Пароль  |
|--------------|---------|---------|
| Пользователь | `admin` | `admin` |

```powershell
fastapi dev --entrypoint app.main:app
```

### Команды для ручной установки
```powershell
git clone https://github.com/DaniilMaksimenko2001/TravelCoreSystem.git
cd TravelCoreSystem\backend

# Виртуальное окружение
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1

# Зависимости
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
pip list

# База данных и пользователь
$env:PYTHONPATH="."
python .\app\utils\create_database.py
uvicorn app.main:app --reload
Ctrl + C
python .\app\utils\add_user.py

# Секретный ключ JWT (задаётся один раз)
setx TRAVELCORE_JWT_SECRET_KEY (python -c "import secrets; print(secrets.token_hex(32))")
$env:TRAVELCORE_JWT_SECRET_KEY = [Environment]::GetEnvironmentVariable("TRAVELCORE_JWT_SECRET_KEY","User")

# Запуск сервера
fastapi dev --entrypoint app.main:app
```
Сервер: http://127.0.0.1:8000, документация API: http://127.0.0.1:8000/docs

## Клиент
В отдельном терминале:
```powershell
cd TravelCoreSystem\client\TravelCoreSystem
dotnet run
```
