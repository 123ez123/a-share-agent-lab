# Start FastAPI Backend Service
Write-Host ">>> Starting A-Share Trading Core Backend on http://localhost:8000..." -ForegroundColor Cyan
Set-Location "$PSScriptRoot\..\services\trading-core"
& .\.venv\Scripts\uvicorn.exe ashare_agent.api.server:app --host 0.0.0.0 --port 8000 --reload
