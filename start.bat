@echo off
rem Starts the PROMEUS backend (port 8000) and dashboard (port 5173) in two windows and opens the browser.
setlocal EnableExtensions

cd /d "%~dp0"

REM Detect the available Python virtual environment
set "PYTHON_EXE="

if defined VIRTUAL_ENV (
    if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
        set "PYTHON_EXE=%VIRTUAL_ENV%\Scripts\python.exe"
    )
)

if not defined PYTHON_EXE if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
if not defined PYTHON_EXE if exist "venv\Scripts\python.exe" set "PYTHON_EXE=venv\Scripts\python.exe"
if not defined PYTHON_EXE if exist "env\Scripts\python.exe" set "PYTHON_EXE=env\Scripts\python.exe"

if not defined PYTHON_EXE (
    echo [FAIL] Python virtual environment not found.
    echo        Activate your environment or run setup.bat.
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [FAIL] Frontend dependencies missing. Run setup.bat first.
    pause
    exit /b 1
)

netstat -ano | findstr ":8000 " | findstr "LISTENING" >nul 2>nul
if not errorlevel 1 (
    echo [FAIL] Port 8000 is already in use. Run stop.bat first to avoid duplicate backend processes.
    exit /b 1
)

netstat -ano | findstr ":5173 " | findstr "LISTENING" >nul 2>nul
if not errorlevel 1 (
    echo [FAIL] Port 5173 is already in use. Run stop.bat first to avoid duplicate frontend processes.
    exit /b 1
)

call "%PYTHON_EXE%" scripts\check_env.py --quick
if errorlevel 1 (
    echo Fix the [FAIL] items above, then run start.bat again.
    pause
    exit /b 1
)

echo Starting backend...
start "PROMEUS Backend" cmd /k "cd /d "%~dp0" && "%PYTHON_EXE%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
echo Starting dashboard...
start "PROMEUS Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo Waiting for the backend to become ready...
set /a tries=0
:wait
set /a tries+=1
curl -s -f http://127.0.0.1:8000/api/health >nul 2>nul && goto ready
if %tries% GEQ 60 (
    echo [FAIL] Backend did not start within 60 s - see the "PROMEUS Backend" window.
    exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto wait

:ready
echo Backend ready.
ping -n 3 127.0.0.1 >nul
start "" http://127.0.0.1:5173
echo.
echo Dashboard:  http://127.0.0.1:5173      API docs: http://127.0.0.1:8000/docs
echo Stop with stop.bat
endlocal
