
$ErrorActionPreference = "Stop"

# Путь к backend относительно расположения скрипта
$BackendPath = Join-Path $PSScriptRoot "backend"

# Перейти в backend
Set-Location $BackendPath

# Разрешить выполнение скриптов
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force

# Проверить наличие виртуального окружения
$ActivateScript = Join-Path $BackendPath "venv\Scripts\Activate.ps1"

if (-not (Test-Path $ActivateScript)) {
    Write-Error "Виртуальное окружение venv не найдено!"
    exit 1
}

# Активировать venv
& $ActivateScript

# Запустить FastAPI
fastapi dev --entrypoint app.main:app
