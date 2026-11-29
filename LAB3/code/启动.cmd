@echo off
cd /d "%~dp0"
python -m shared_ledger serve --open
pause
