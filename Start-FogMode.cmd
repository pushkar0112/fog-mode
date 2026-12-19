@echo off
setlocal
cd /d "%~dp0"
set "STACK=docker compose -f infrastructure/local/docker-compose.yml --profile app"
if /i "%~1"=="stop" (
  %STACK% down
  exit /b
)
docker info >nul 2>&1
if errorlevel 1 (
  echo Start Docker Desktop in Linux containers mode and retry.
  goto failed
)
%STACK% up -d --build --wait
if errorlevel 1 goto failed
if /i "%~1"=="setup" (
  echo Loading the sample replaces existing demo passenger journeys and notifications.
  choice /C YN /M "Load sample data"
  if not errorlevel 2 (
    %STACK% exec -T api python -m app.db.seed
    if errorlevel 1 goto failed
  )
)
echo Open http://localhost:3000/demo and click Run all scenarios.
start "" "http://localhost:3000/demo"
exit /b 0
:failed
echo Check Docker Desktop and available ports 3000, 8000 and 5432.
pause
exit /b 1
