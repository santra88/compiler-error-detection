@echo off
cd /d "%~dp0"
echo Starting OptiCore Compiler Optimization Toolkit...
python -m backend.server %*
pause
