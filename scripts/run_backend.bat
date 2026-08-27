@echo off
chcp 65001 >nul
cd /d "%~dp0..\services\trading-core"
.venv\Scripts\python.exe -m uvicorn ashare_agent.api.server:app --host 127.0.0.1 --port 8000
