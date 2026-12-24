# PowerShell equivalent of start.bat.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent; Set-Location $root
if (-not (Test-Path .venv\Scripts\python.exe) -or -not (Test-Path frontend\node_modules)) { & "$PSScriptRoot\setup.ps1" }
& .\.venv\Scripts\python.exe scripts\check_env.py --quick; if ($LASTEXITCODE -ne 0) { throw 'Fix the [FAIL] items above first.' }
Start-Process -WindowStyle Normal -FilePath .\.venv\Scripts\python.exe -ArgumentList '-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory $root
Start-Process -WindowStyle Normal -FilePath npm.cmd -ArgumentList 'run','dev' -WorkingDirectory "$root\frontend"
for ($i = 0; $i -lt 60; $i++) { try { Invoke-RestMethod http://127.0.0.1:8000/api/health | Out-Null; break } catch { Start-Sleep 1 } }
Start-Process 'http://127.0.0.1:5173'
Write-Host 'Dashboard: http://127.0.0.1:5173   API docs: http://127.0.0.1:8000/docs   (stop with scripts\stop.ps1)'
