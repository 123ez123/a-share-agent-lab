@echo off
chcp 65001 >nul
title A股价格行为交易系统 - 启动器
echo ============================================
echo   A股价格行为交易系统 一键启动
echo ============================================
echo.

cd /d "%~dp0.."

echo [1/2] 启动后端 (端口 8000)...
start "A股后端API" cmd /k "cd /d %~dp0..\services\trading-core && .venv\Scripts\python.exe -m uvicorn ashare_agent.api.server:app --host 127.0.0.1 --port 8000"

echo [2/2] 启动前端 (端口 5173)...
start "A股前端训练舱" cmd /k "cd /d %~dp0..\apps\web && npx vite --port 5173 --host 127.0.0.1"

timeout /t 5 >nul
echo.
echo ============================================
echo   启动完成！
echo   前端: http://127.0.0.1:5173
echo   后端: http://127.0.0.1:8000/docs
echo ============================================
echo.
echo 关闭：分别关闭两个弹出的黑色窗口即可。
echo.
pause
