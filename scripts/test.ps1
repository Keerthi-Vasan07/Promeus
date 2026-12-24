# PowerShell equivalent of test.bat.
Set-Location (Split-Path $PSScriptRoot -Parent)
$failed = $false
& .\.venv\Scripts\python.exe -m pytest; if ($LASTEXITCODE) { $failed = $true }
Push-Location frontend; npm test; if ($LASTEXITCODE) { $failed = $true }; npm run build; if ($LASTEXITCODE) { $failed = $true }; Pop-Location
if (Get-Command gcc -ErrorAction SilentlyContinue) { & .\.venv\Scripts\python.exe embedded\tests\run_parity.py; if ($LASTEXITCODE) { $failed = $true } } else { Write-Host 'embedded C parity: SKIPPED (gcc not installed)' }
if ($failed) { Write-Host 'SOME TESTS FAILED'; exit 1 } else { Write-Host 'ALL TESTS PASSED' }
