@echo off
rem Runs every test suite: backend (pytest), frontend (vitest + production build), C reference parity (if gcc is installed).
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHON_EXE="
if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" set "PYTHON_EXE=%VIRTUAL_ENV%\Scripts\python.exe"
if not defined PYTHON_EXE if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
if not defined PYTHON_EXE if exist "venv\Scripts\python.exe" set "PYTHON_EXE=venv\Scripts\python.exe"
if not defined PYTHON_EXE ( echo [FAIL] No Python virtual environment found. Run setup.bat first. & exit /b 1 )
set FAILED=0
echo ==== backend tests ====
call "%PYTHON_EXE%" -m pytest || set FAILED=1
echo ==== frontend tests ====
pushd frontend
call npm test || set FAILED=1
echo ==== frontend production build ====
call npm run build || set FAILED=1
popd
where gcc >nul 2>nul
if errorlevel 1 ( echo ==== embedded C parity: SKIPPED ^(gcc not installed^) ==== ) else (
  echo ==== embedded C parity ====
  call "%PYTHON_EXE%" embedded\tests\run_parity.py || set FAILED=1
)
if "%FAILED%"=="1" ( echo. & echo SOME TESTS FAILED & exit /b 1 )
echo. & echo ALL TESTS PASSED
endlocal
