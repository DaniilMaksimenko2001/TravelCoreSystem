# TravelCore
Стек: FAST API,Pydantic,Starlette,SQL Alchemy
База данных: MS SQL Server (pyodbc)

Установка виртуального окружения:
python -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1

Сохранение зависимостей:
pip freeze > requirements.txt

Запуск:
fastapi dev --entrypoint app.main:app
uv run fastapi dev
uvicorn app.main:app --reload

Документация:
http://127.0.0.1:8000/docs — Swagger UI
http://127.0.0.1:8000/redoc — ReDoc
http://127.0.0.1:8000/openapi.json — «сырая» спецификация OpenAPI

Пример консольного запроса:
Invoke-RestMethod -Uri "http://127.0.0.1:8000/users" -Method POST -Headers @{ "Content-Type" = "application/json"; "accept" = "application/json" } -Body '{ "username": "Daniil" }'

Очистка кэша:
Get-ChildItem -Recurse -Filter "__pycache__" | Remove-Item -Recurse -Force

Создание базы:
python -m app.utils.create_database

Alembic:
alembic init alembic
alembic revision --autogenerate -m "initial"
alembic upgrade head