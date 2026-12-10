@echo off
setlocal
cd /d "%~dp0"
title Build Hex7Calc.exe

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

echo Installing / updating PyInstaller ...
%PY% -m pip install --upgrade pyinstaller
if errorlevel 1 (
  echo Could not install PyInstaller. Check your internet connection.
  pause
  exit /b 1
)

echo Building Hex7Calc.exe ...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name Hex7Calc --icon icon.ico --add-data "icon.ico;." hex7calc.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)

copy /y "dist\Hex7Calc.exe" "Hex7Calc.exe" >nul
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
del /q Hex7Calc.spec 2>nul

echo.
echo Done. Your app is: %~dp0Hex7Calc.exe
pause
