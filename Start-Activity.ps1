param(
    [ValidateSet('Status','Observe','Kubernetes','Airflow','Stop')][string]$Mode='Status',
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
        Run docker image inspect --format '{{.RepoTags}}' mlops-activity-api:local prom/prometheus:v3.5.0 prom/alertmanager:v0.28.1 grafana/grafana:12.1.1 jaegertracing/all-in-one:1.69.0 otel/opentelemetry-collector:0.131.0 kindest/node:v1.34.0 mlops-activity-airflow:local
        Run .tools/kind.exe --version
        Run .tools/helm.exe version --short
        Run .tools/kubectl.exe version --client
        if (!(Test-Path .tools/ddn.exe)) { throw 'The Hasura DDN CLI is missing.' }
        Run .cache/promptql/Scripts/python.exe promptql_query.py --help
    }
    Observe {
        if ($Slack) {
            if (!(Test-Path .cache/slack-webhook.txt)) { throw 'Configure .cache/slack-webhook.txt first.' }
            Run docker compose -f compose.yaml -f compose.slack.yaml up -d --no-build --pull never
        } else {
            Run docker compose up -d --no-build --pull never
        }
    }
    Kubernetes {
        $env:KUBECONFIG = "$PSScriptRoot/.cache/kubeconfig"
        if ('activity' -notin @(Run .tools/kind.exe get clusters)) {
            Run docker image inspect --format '{{.Id}}' kindest/node:v1.34.0
            Run .tools/kind.exe create cluster --name activity --image kindest/node:v1.34.0 --wait 120s
        } else {
            if ((Run docker inspect --format '{{.State.Running}}' activity-control-plane) -eq 'false') {
                Run docker start activity-control-plane
            }
            Run .tools/kind.exe export kubeconfig --name activity
        }
        Run .tools/kind.exe load docker-image mlops-activity-api:local --name activity
        Run .tools/kubectl.exe --context kind-activity apply -f k8s/api.yaml
        Run .tools/kubectl.exe --context kind-activity rollout status deployment/activity-api --timeout=120s
        Write-Host '.tools/kubectl.exe --kubeconfig .cache/kubeconfig port-forward svc/activity-api 8001:8000'
    }
    Airflow {
        Run docker compose -f compose.airflow.yaml up -d --no-build --pull never
    }
    Stop {
        Run docker compose down
        Run docker compose -f compose.airflow.yaml down
        if ((Test-Path .tools/kind.exe) -and 'activity' -in @(Run .tools/kind.exe get clusters)) {
            $env:KUBECONFIG = "$PSScriptRoot/.cache/kubeconfig"
            Run .tools/kind.exe delete cluster --name activity
        }
    }
}
