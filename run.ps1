Set-Location $PSScriptRoot
Write-Host "Starting OptiCore Compiler Optimization Toolkit..." -ForegroundColor Cyan
python -m backend.server @args
