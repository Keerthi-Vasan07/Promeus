
@echo off
rem PROMEUS setup (Windows 11). Usage: setup.bat [--lite]
rem Reuses existing Python environment. Never creates a new one.

setlocal EnableExtensions
cd /d "%~dp0"

echo.
echo ==== PROMEUS setup ====

rem Detect existing Python environment
set "VENV_PY="

if defined VIRTUAL_ENV (
    if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
        set "VENV_PY=%VIRTUAL_ENV%\Scripts\python.exe"
    )
)

if not defined VENV_PY (
    for %%D in (env venv .venv) do (
        if exist "%%D\Scripts\python.exe" (
            set "VENV_PY=%%D\Scripts\python.exe"
            goto :ENV_FOUND
        )
    )
)

:ENV_FOUND

if not defined VENV_PY (
    echo [FAIL] No existing Python environment found.
    echo        Expected env, venv, or .venv folder.
    echo        Activate your existing environment and retry.
    exit /b 1
)

echo [INFO] Using existing environment: %VENV_PY%

rem Check Python version
"%VENV_PY%" -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
    echo [FAIL] Python 3.10 or newer is required.
    exit /b 1
)

rem Check Node.js
where node >nul 2>nul
if errorlevel 1 (
    echo [FAIL] Node.js was not found.
    echo        Install from https://nodejs.org/
    exit /b 1
)

echo [1/6] Existing virtual environment detected. No new environment created.

echo [2/6] Installing backend dependencies...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 (
    echo [FAIL] pip upgrade failed.
    exit /b 1
)

"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [FAIL] pip install failed.
    exit /b 1
)

if /I not "%~1"=="--lite" (
    echo       Installing optional semantic-embedding dependencies...
    "%VENV_PY%" -m pip install -r requirements-ml.txt
    if errorlevel 1 (
        echo [WARN] sentence-transformers not installed.
        echo        Lexical embedding fallback will be used.
    )
)

if not exist .env (
    copy /Y .env.example .env >nul
    echo [3/6] Created .env from .env.example
) else (
    echo [3/6] .env exists.
)

echo [4/6] Installing frontend dependencies...
pushd frontend

call npm install --no-audit --no-fund
if errorlevel 1 (
    popd
    echo [FAIL] npm install failed.
    exit /b 1
)

popd

echo [5/6] Initialising database (migrations + seed data)...

"%VENV_PY%" -m backend.cli init-db
if errorlevel 1 (
    echo [FAIL] Database initialisation failed.
    echo        Run: python scripts\check_env.py
    exit /b 1
)

echo [6/6] Checking Ollama...

where ollama >nul 2>nul

if errorlevel 1 (
    echo [WARN] Ollama is not installed.
    echo        Install: https://ollama.com/download
    echo        Without it, feedback analysis will remain pending.
    echo        Set FEEDBACK_BACKEND=offline_demo in .env to explore the UI.
) else (
    ollama list 2>nul | findstr /I "qwen3:4b" >nul

    if errorlevel 1 (
        choice /C YN /T 20 /D N /M "Model qwen3:4b is not pulled. Pull it now (about 2.6 GB)"
        if not errorlevel 2 ollama pull qwen3:4b
    ) else (
        echo       qwen3:4b is available.
    )
)

echo.
echo Checking environment...

"%VENV_PY%" scripts\check_env.py --quick

echo.
echo Setup finished. Next: start.bat

endlocal
