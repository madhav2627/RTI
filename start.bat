@echo off
setlocal EnableExtensions
title RTI - Requirement Traceability Intelligence

cd /d "%~dp0"

echo ============================================================
echo   RTI - Requirement Traceability Intelligence
echo ============================================================
echo.

REM Check or create virtual environment
if exist ".venv\Scripts\python.exe" goto :venv_ready

echo [1/3] Virtual environment not found. Setting up .venv...
where python >nul 2>&1
if errorlevel 1 (
    where py >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Python is not installed or not on PATH.
        echo Please install Python 3.12+ from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    py -3 -m venv .venv
) else (
    python -m venv .venv
)

if errorlevel 1 (
    echo [ERROR] Failed to create the Python virtual environment.
    pause
    exit /b 1
)

echo [2/3] Installing required packages...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies from requirements.txt.
    pause
    exit /b 1
)

:venv_ready
REM Remind user if .env is missing or still uses the placeholder API key
if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo [INFO] Created .env from .env.example.
        echo [NOTE] Add your GEMINI_API_KEY inside .env for live AI analysis.
        echo.
    )
) else (
    findstr /I /C:"your_gemini_api_key_here" ".env" >nul 2>&1
    if not errorlevel 1 (
        echo [NOTE] GEMINI_API_KEY in .env still looks like a placeholder.
        echo        Edit .env with your Google AI Studio key for live AI analysis.
        echo.
    )
)

REM Stop any older RTI/BriefReady app.py instance already holding port 5000
powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue; foreach ($c in $conns) { $p = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c.OwningProcess) -ErrorAction SilentlyContinue; if ($p -and $p.CommandLine -like '*app.py*') { Write-Host '[INFO] Stopping older RTI server (PID' $c.OwningProcess ')...'; Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue; if ($p.ParentProcessId) { $par = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $p.ParentProcessId) -ErrorAction SilentlyContinue; if ($par -and $par.CommandLine -like '*app.py*') { Stop-Process -Id $par.ProcessId -Force -ErrorAction SilentlyContinue } } } }"
timeout /t 1 /nobreak >nul

echo [INFO] Starting RTI server on http://127.0.0.1:5000
echo [INFO] Your browser will open automatically in 2 seconds.
echo [INFO] Keep this window open while using the app. Press Ctrl+C to stop.
echo.

REM Open the browser shortly after Flask begins listening
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:5000"

".venv\Scripts\python.exe" app.py
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo [ERROR] Server stopped with exit code %EXIT_CODE%.
) else (
    echo [INFO] RTI server stopped.
)
pause
exit /b %EXIT_CODE%
