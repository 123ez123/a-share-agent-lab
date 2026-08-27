@echo off
title Backend API - A-Share Trading Lab
cd /d "%~dp0..\services\trading-core"
.venv\Scripts\python.exe -m uvicorn ashare_agent.api.server:app --host 127.0.0.1 --port 8000
