# PowerShell equivalent of setup.bat.  Run: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 [-Lite]
param([switch]$Lite)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = if (Get-Command py -ErrorAction SilentlyContinue) { 'py', '-3' } elseif (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { $null }
if (-not $py) { throw 'Python 3.10+ not found. Install from https://www.python.org/downloads/' }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js not found. Install the LTS version from https://nodejs.org/' }
if (-not (Test-Path .venv)) { & $py[0] $py[1..($py.Length)] -m venv .venv }
$venvPy = '.\.venv\Scripts\python.exe'
& $venvPy -m pip install --upgrade pip | Out-Null
& $venvPy -m pip install -r requirements.txt
if (-not $Lite) { try { & $venvPy -m pip install -r requirements-ml.txt } catch { Write-Warning 'sentence-transformers not installed; lexical fallback will be used.' } }
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host 'Created .env' }
Push-Location frontend; npm install --no-audit --no-fund; Pop-Location
& $venvPy -m backend.cli init-db
if (Get-Command ollama -ErrorAction SilentlyContinue) {
  if (-not (ollama list 2>$null | Select-String 'qwen3:4b')) { $a = Read-Host 'Pull qwen3:4b now (~2.6 GB)? [y/N]'; if ($a -match '^[yY]') { ollama pull qwen3:4b } }
} else { Write-Warning 'Ollama not installed (https://ollama.com/download). Feedback analysis will stay pending; or set FEEDBACK_BACKEND=offline_demo.' }
& $venvPy scripts\check_env.py --quick
Write-Host 'Setup finished. Next: scripts\start.ps1'
