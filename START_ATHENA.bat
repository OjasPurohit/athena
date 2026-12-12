@echo off
title Project Athena -- One-Click SOC Launcher
cd /d "C:\Work\SY\athena\athena"

set "DOCKER_BIN=%ProgramFiles%\Docker\Docker\resources\bin"
if exist "%DOCKER_BIN%\docker.exe" set "PATH=%DOCKER_BIN%;%PATH%"

echo ============================================================
echo   PROJECT ATHENA -- Autonomous Honeypot SOC Launcher
echo ============================================================
echo.

echo [0/4] Installing Python + Node dependencies (if needed)...
python -m pip install -r requirements.txt -q
if not exist "dashboard\node_modules\" (
  pushd dashboard
  call npm install
  popd
)
echo.

echo [1/4] Starting Docker stack (Cowrie, Elasticsearch, Kibana, Filebeat)...
docker compose up -d
if errorlevel 1 (
  echo.
  echo [WARN] Docker did not start. Open "Docker Desktop" from the Start menu,
  echo        wait until it shows "Engine running", then run this script again.
  echo        The API and dashboard can still start, but demos need Cowrie + ES.
  echo.
)
echo.

echo [2/4] Launching FastAPI Backend + Auto-ML Engine (Port 8000)...
start "Athena FastAPI + ML Engine" cmd /k "cd /d C:\Work\SY\athena\athena && python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload"

echo [3/4] Launching React SOC Dashboard (Port 5173)...
start "Athena React Dashboard" cmd /k "cd /d C:\Work\SY\athena\athena\dashboard && npm run dev"

timeout /t 4 /nobreak >nul
start http://localhost:5173
echo.
echo [4/4] Open http://localhost:5173
echo      Health check: http://localhost:8000/health
echo.
pause
