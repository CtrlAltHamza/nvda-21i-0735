@echo off
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -NoExit -ExecutionPolicy Bypass -Command "$env:Path = ((Join-Path (Get-Location).Path '.tools') + ';' + $env:Path); $env:KUBECONFIG = Join-Path (Get-Location).Path '.cache/kubeconfig'; if (Test-Path '.venv/Scripts/Activate.ps1') { & '.venv/Scripts/Activate.ps1' }; Write-Host 'Classroom check: .\Start-Activity.ps1 Status'"
