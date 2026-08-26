# Windows Setup Script for A-Share Agent Lab
Write-Host ">>> [1/3] Setting up Python virtual environment with uv..." -ForegroundColor Cyan
Set-Location "$PSScriptRoot\..\services\trading-core"
uv venv --python 3.12 .venv
uv pip install -e .

Write-Host ">>> [2/3] Installing Frontend Dependencies..." -ForegroundColor Cyan
Set-Location "$PSScriptRoot\..\apps\web"
pnpm install

Write-Host ">>> [3/3] Initial Setup Complete!" -ForegroundColor Green
Set-Location "$PSScriptRoot\.."
