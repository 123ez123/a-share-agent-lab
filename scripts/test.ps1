# Run Test Suite
Write-Host ">>> Running Core Engine Test Suite..." -ForegroundColor Cyan
Set-Location "$PSScriptRoot\..\services\trading-core"
& .\.venv\Scripts\pytest.exe -v tests/test_core_engine.py
