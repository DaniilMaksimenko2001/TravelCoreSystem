# TravelCoreSystem
## Сервер
cd C:\Users\Danii\Documents\Projects\TravelCoreSystem\backend
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
fastapi dev --entrypoint app.main:app

## Клиент
cd C:\Users\Danii\Documents\Projects\TravelCoreSystem\client\TravelCoreClient
dotnet run