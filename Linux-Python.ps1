$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .cache/linux-venv/bin/python)) {
    throw 'The local Ubuntu Python environment is missing. Run Prepare.ps1 before class.'
}
$startPython = "import os, sys; os.environ['PATH'] = os.path.dirname(sys.executable) + ':' + os.environ['PATH']; os.environ['DVC_NO_ANALYTICS'] = 'true'; os.execv(sys.executable, [sys.executable, *sys.argv[1:]])"
wsl.exe -d Ubuntu-24.04 -- .cache/linux-venv/bin/python -c $startPython @args
exit $LASTEXITCODE
