@echo off
rem Stops PROMEUS backend and dashboard (by window title and by listening port).
echo Stopping PROMEUS...
taskkill /FI "WINDOWTITLE eq PROMEUS Backend*" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq PROMEUS Frontend*" /T /F >nul 2>nul
for %%P in (8000 5173) do (
  for /f "tokens=5" %%I in ('netstat -ano ^| findstr ":%%P " ^| findstr LISTENING') do taskkill /PID %%I /T /F >nul 2>nul
)
echo Done.
