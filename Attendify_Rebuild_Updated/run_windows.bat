
@echo off
title Attendify RFID Attendance System
setlocal

cd /d "%~dp0"

echo ==========================================
echo       ATTENDIFY RFID ATTENDANCE SYSTEM
echo ==========================================
echo.

if not exist "backend\app.py" (
    echo ERROR: backend\app.py was not found.
    echo Check your project folder.
    pause
    exit /b 1
)

if not exist "backend\.env" (
    if exist "backend\.env.example" (
        copy "backend\.env.example" "backend\.env" >nul
        echo Created backend\.env from the example.
        echo Edit backend\.env with your local MySQL password and private keys, then run this file again.
        pause
        exit /b 1
    ) else (
        echo ERROR: .env.example was not found.
        pause
        exit /b 1
    )
)

echo Checking Python...
py --version
if errorlevel 1 (
    echo ERROR: Python launcher was not found.
    pause
    exit /b 1
)

echo.
echo Installing required packages...
py -m pip install -r "backend\requirements.txt"
if errorlevel 1 (
    echo ERROR: Package installation failed.
    pause
    exit /b 1
)

echo.
echo Starting Attendify...
cd /d "%~dp0backend"
py app.py

echo.
echo Attendify has stopped.
pause
