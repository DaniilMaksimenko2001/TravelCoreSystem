$ErrorActionPreference = "Stop"

# Останавливает скрипт, если python завершился с ошибкой
function Invoke-Python {
    python @args
    if ($LASTEXITCODE -ne 0) { throw "Ошибка: python $args" }
}

Push-Location (Join-Path $PSScriptRoot "backend")
try {
    $Marker = ".venv\.setup_done"
    $FirstRun = -not (Test-Path $Marker)

    if (-not (Test-Path ".venv\Scripts\Activate.ps1")) {
        py -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Не удалось создать .venv" }
    }
    & ".\.venv\Scripts\Activate.ps1"
    $env:PYTHONPATH = "."

    # Секретный ключ JWT (создаётся только один раз)
    $Key = [Environment]::GetEnvironmentVariable("TRAVELCORE_JWT_SECRET_KEY", "User")
    if (-not $Key) {
        $Key = python -c "import secrets; print(secrets.token_hex(32))"
        [Environment]::SetEnvironmentVariable("TRAVELCORE_JWT_SECRET_KEY", $Key, "User")
    }
    $env:TRAVELCORE_JWT_SECRET_KEY = $Key

    if ($FirstRun) {
        Write-Host "Первый запуск: настройка..." -ForegroundColor Cyan
        Invoke-Python -m pip install --upgrade pip
        Invoke-Python -m pip install -r requirements.txt
        Invoke-Python .\app\utils\create_database.py
        Invoke-Python -c "from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app); c.__enter__(); c.__exit__(None, None, None)"
        Invoke-Python .\app\utils\add_user.py
        New-Item -ItemType File -Path $Marker | Out-Null
    }

    fastapi dev --entrypoint app.main:app
}
finally {
    Pop-Location
}
