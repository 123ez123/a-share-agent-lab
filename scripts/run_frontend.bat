@echo off
chcp 65001 >nul
cd /d "%~dp0..\apps\web"
npx vite --port 5173 --host 127.0.0.1
