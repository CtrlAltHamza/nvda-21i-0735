param([switch]$PythonOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Run($Program) {
    & $Program @args
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}
New-Item -ItemType Directory -Force .cache,.tools | Out-Null
if (!(Test-Path .tools/uv.exe)) {
    Run curl.exe -fsSL --retry 2 https://github.com/astral-sh/uv/releases/download/0.9.26/uv-x86_64-pc-windows-msvc.zip -o .cache/uv.zip
    Expand-Archive .cache/uv.zip .tools -Force
}
$env:UV_PYTHON_INSTALL_DIR = "$PSScriptRoot/.cache/python"
$env:UV_CACHE_DIR = "$PSScriptRoot/.cache/uv"
$env:UV_HTTP_TIMEOUT = '180'
$env:UV_CONCURRENT_DOWNLOADS = '4'
Run .tools/uv.exe python install 3.12 --no-bin
foreach ($name in @('requirements','requirements.api')) {
    if (!(Test-Path "$name.txt")) {
        Run .tools/uv.exe pip compile "$name.in" --python-version 3.12 --no-header -o "$name.txt"
    }
}
if (!(Test-Path .venv/Scripts/python.exe)) { Run .tools/uv.exe venv --python 3.12 .venv }
Run .tools/uv.exe pip sync --python .venv/Scripts/python.exe requirements.txt
Run .venv/Scripts/python.exe -m pytest -q
if (!(Test-Path .cache/linux-venv/bin/python)) {
    Run wsl.exe -d Ubuntu-24.04 -- python3 -m venv --without-pip --copies .cache/linux-venv
}
$linuxLock = '.cache/requirements.linux.txt'
Get-Content requirements.txt | Where-Object { $_ -notmatch '^pywin32==|^pywinpty==' } |
    Set-Content $linuxLock -Encoding ascii
Get-Content requirements.linux.in | Add-Content $linuxLock -Encoding ascii
$pipWheel = Get-ChildItem .cache/python -Recurse -File -Filter 'pip-*.whl' | Select-Object -First 1
$relativeWheel = (Resolve-Path -Relative -LiteralPath $pipWheel.FullName).Replace('\','/')
$pipArgs = @('install', '--find-links', '.cache/wheelhouse', '-r', $linuxLock)
New-Item -ItemType Directory -Force .cache/wheelhouse | Out-Null
Run wsl.exe -d Ubuntu-24.04 -- env "PYTHONPATH=$relativeWheel" .cache/linux-venv/bin/python -m pip @pipArgs
Run wsl.exe -d Ubuntu-24.04 -- env "PYTHONPATH=$relativeWheel" .cache/linux-venv/bin/python -m pip install --no-index $relativeWheel
if (!(Test-Path .dvc/config)) {
    if (!(Test-Path .git)) { Run git init -b main }
    Run powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./Linux-Python.ps1 -m dvc init
}
if ($PythonOnly) { exit 0 }
if ((docker desktop status --format '{{.Status}}' 2>$null) -ne 'running') {
    docker desktop start --detach
}
$deadline = (Get-Date).AddMinutes(3)
do {
    $engine = docker info --format '{{.OSType}}' 2>$null
    if ($engine -eq 'linux') { break }
    if ((Get-Date) -gt $deadline) { throw 'Docker Desktop Linux engine did not become ready.' }
    Start-Sleep 3
} while ($true)
Run docker compose pull --ignore-buildable
Run docker compose build api
