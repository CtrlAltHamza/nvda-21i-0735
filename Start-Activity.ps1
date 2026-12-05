param(
    [ValidateSet('Status','Observe','Stop')][string]$Mode='Status',
    [switch]$Slack
)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
function Run($Program) {
    & $Program @args
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}
function Test-DockerReady {
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $engine = docker info --format '{{.OSType}}' 2>$null
        return ($LASTEXITCODE -eq 0 -and $engine -eq 'linux')
    } finally {
        $ErrorActionPreference = $previousPreference
    }
}
if (-not (Test-DockerReady)) {
    Run docker desktop start --detach
    $deadline = (Get-Date).AddMinutes(3)
    while (-not (Test-DockerReady)) {
        if ((Get-Date) -gt $deadline) { throw 'Docker Desktop Linux engine did not become ready.' }
        Start-Sleep 3
    }
}
switch ($Mode) {
    Status {
        Run .venv/Scripts/python.exe -m pytest -q
        Run powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./Linux-Python.ps1 -m dvc version
        Run docker compose config --quiet
        Run docker image inspect --format '{{.RepoTags}}' nvda-market-intelligence:local prom/prometheus:v3.5.0 prom/alertmanager:v0.28.1 grafana/grafana:12.1.1 jaegertracing/all-in-one:1.69.0 otel/opentelemetry-collector:0.131.0
    }
    Observe {
        if ($Slack) {
            if (!(Test-Path .cache/slack-webhook.txt)) { throw 'Configure .cache/slack-webhook.txt first.' }
            Run docker compose -f compose.yaml -f compose.slack.yaml up -d --no-build --pull never
        } else {
            Run docker compose up -d --no-build --pull never
        }
    }
    Stop {
        Run docker compose down
    }
}
