@echo off
title Frontend Lab - A-Share Trading Lab
cd /d "%~dp0..\apps\web"
npx vite --port 5173 --host 127.0.0.1
