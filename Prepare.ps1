param([switch]$PythonOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Run($Program) {
    & $Program @args
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}
New-Item -ItemType Directory -Force .cache,.tools,.references | Out-Null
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
if (!(Test-Path requirements.promptql.txt)) {
    Run .tools/uv.exe pip compile requirements.promptql.in --constraint requirements.api.txt --python-version 3.12 --no-header -o requirements.promptql.txt
}
if (!(Test-Path .cache/promptql/Scripts/python.exe)) {
    Run .tools/uv.exe venv --python 3.12 .cache/promptql
}
Run .tools/uv.exe pip sync --python .cache/promptql/Scripts/python.exe requirements.promptql.txt
Run .cache/promptql/Scripts/python.exe promptql_query.py --help
if ($PythonOnly) { exit 0 }
if (!(Test-Path .tools/ddn.exe)) {
    Run curl.exe -fsSL --retry 2 https://graphql-engine-cdn.hasura.io/ddn/cli/v4/v3.10.1/cli-ddn-windows-amd64.exe -o .cache/ddn.exe
    $expectedHash = '5A660E9553AC2627612055686B03B492ED5E3E2529E35E054BAF563ACC49C222'
    if ((Get-FileHash .cache/ddn.exe -Algorithm SHA256).Hash -ne $expectedHash) {
        throw 'The downloaded Hasura DDN CLI does not match the expected checksum.'
    }
    Move-Item .cache/ddn.exe .tools/ddn.exe
}
if (!(Test-Path .tools/kind.exe)) {
    Run curl.exe -fsSL --retry 2 https://kind.sigs.k8s.io/dl/v0.30.0/kind-windows-amd64 -o .cache/kind.exe
    Move-Item .cache/kind.exe .tools/kind.exe
}
if (!(Test-Path .tools/helm.exe)) {
    Run curl.exe -fsSL --retry 2 https://get.helm.sh/helm-v3.18.6-windows-amd64.zip -o .cache/helm.zip
    Expand-Archive .cache/helm.zip .cache/helm -Force
    Copy-Item .cache/helm/windows-amd64/helm.exe .tools/helm.exe
}
if (!(Test-Path .tools/kubectl.exe)) {
    Run curl.exe -fsSL --retry 2 https://dl.k8s.io/release/v1.34.0/bin/windows/amd64/kubectl.exe -o .cache/kubectl.exe
    Move-Item .cache/kubectl.exe .tools/kubectl.exe
}
foreach ($repo in @('student-ml-api','mlops-cd-demo','mlops-agent')) {
    if (!(Test-Path ".references/$repo/.git")) {
        Run git clone "https://github.com/CtrlAltHamza/$repo.git" ".references/$repo"
    }
}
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
Run docker pull kindest/node:v1.34.0
Run docker pull apache/airflow:3.0.6
Run docker build -t mlops-activity-airflow:local -f Dockerfile.airflow .
