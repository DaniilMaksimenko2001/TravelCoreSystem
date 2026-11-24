# TravelCoreSystem
## Сервер
cd C:\Users\Danii\Documents\Projects\TravelCoreSystem\backend
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
fastapi dev --entrypoint app.main:app

Быстрый запуск:
.\run.ps1

## Клиент
cd C:\Users\Danii\Documents\Projects\TravelCoreSystem\client\TravelCoreClient
dotnet run