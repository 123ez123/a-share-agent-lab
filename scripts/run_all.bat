@echo off
title A-Share Trading Lab - Launcher
echo ============================================
echo   A-Share Price Action Trading Lab
echo   One-click Start / Restart
echo ============================================
echo.
cd /d "%~dp0.."

echo [0/3] Killing old services on ports 8000/5173 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do taskkill /f /pid %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :5173 ^| findstr LISTENING') do taskkill /f /pid %%a >nul 2>&1
ping -n 3 127.0.0.1 >nul
echo   Done.
echo.

echo [1/3] Starting backend  (port 8000) ...
start "Backend API" cmd /k "cd /d %~dp0..\services\trading-core && .venv\Scripts\python.exe -m uvicorn ashare_agent.api.server:app --host 127.0.0.1 --port 8000"

echo [2/3] Starting frontend (port 5173) ...
start "Frontend Lab" cmd /k "cd /d %~dp0..\apps\web && npx vite --port 5173 --host 127.0.0.1"

echo [3/3] Waiting for services (8s) ...
ping -n 9 127.0.0.1 >nul
echo.
echo ============================================
echo   ALL SET!
echo   Frontend: http://127.0.0.1:5173
echo   Backend : http://127.0.0.1:8000/docs
echo ============================================
echo.
start "" http://127.0.0.1:5173
echo To stop: close the two black windows, or run scripts\stop_all.bat
pause
