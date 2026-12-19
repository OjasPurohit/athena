@echo off
setlocal
cd /d "%~dp0"
title Athena
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto failed
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import fastapi, sklearn, uvicorn, numpy, psutil, httpx, websockets; from deploy.local import application" >nul 2>&1
if errorlevel 1 (
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
echo Open http://127.0.0.1:8001/ after startup. Press Ctrl+C to stop.
"%PY%" -m deploy demo
if errorlevel 1 goto failed
exit /b 0
:failed
echo Athena could not start. Check the error above and the setup guide in README.md.
pause
exit /b 1
