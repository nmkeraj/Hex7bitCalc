@echo off
cd /d "%~dp0"
where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw hex7calc.py
) else (
  start "" pythonw hex7calc.py
)
