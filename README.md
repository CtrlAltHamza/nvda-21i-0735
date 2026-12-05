# MLOps classroom workspace

## NVDA lab progress

The instructor's [NVDA Market Intelligence specification](https://github.com/hammadmajeed/mlops_fall_26_open_lab) is the implementation contract. The supplied multi-symbol CSV is retained locally at `data/source/all_stocks_5yr.csv`. `extract_nvda.py` filters NVDA and validates the required six OHLCV columns. `data/nvda.csv` is DVC-tracked, and the repository-packaged `data/dvc-store` makes its data object recoverable from a fresh clone. Commit `aa0d409` contains the first 1,000-session snapshot; the current snapshot contains all 1,259 NVDA sessions through 2018-02-07.

```powershell
.\.venv\Scripts\python.exe extract_nvda.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Linux-Python.ps1 -m dvc pull
.\.venv\Scripts\python.exe -m pytest tests/test_data.py -q
```

## Model evidence

`train.py` builds past-only features and next-session direction labels. It records each candidate with parameters, dataset hash, chronological validation/test metrics, and a model artifact in `evidence/mlruns`. `promote.py` applies the fixed Brier quality gate from `src/lifecycle.py`. The first candidate was rejected and `nvda-v2` is the current serving model in `evidence/model-manifest.json`. `evidence/promotion.jsonl` records both decisions. Full policy rationale and measured values are in `DECISIONS.md`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Linux-Python.ps1 train.py --version nvda-v2
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Linux-Python.ps1 promote.py evidence/nvda-v2-manifest.json
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Linux-Python.ps1 -m pytest tests/test_data.py tests/test_model.py tests/test_lifecycle.py -q
```

Double-click `Activity.cmd` to open PowerShell with Python, the local CLI tools, and the isolated Kubernetes configuration ready. The launcher starts Docker Desktop when needed. The workspace uses a portable Python 3.12 environment at `.venv`, with downloaded tools in `.tools` and reference assignments in `.references`.

```powershell
.\Start-Activity.ps1 Status
python -m pytest -q
.\Linux-Python.ps1 -m dvc repro --force
.\Linux-Python.ps1 -m mlflow server --host 127.0.0.1 --port 5000 --workers 1 --backend-store-uri sqlite:///mlflow.db
```

## Local services

Run the corresponding mode via `.\Start-Activity.ps1 <mode>` from the activity shell. The launchers use existing images. Run `Prepare.ps1` ahead of class if a dependency or image is missing. Run the services you need.

This machine also has Windows and Linux wheels in `.cache/wheelhouse`. If the Windows environment needs repair without network access, run `.tools/uv.exe pip sync --offline --no-index --find-links .cache/wheelhouse --python .venv/Scripts/python.exe requirements.txt`.

`Linux-Python.ps1` uses the workspace Python environment in the existing Ubuntu 24.04 WSL distribution. Use it for DVC, scikit-learn training, and MLflow. Windows application control blocked native libraries used by DVC and scikit-learn. The Windows environment runs the API tests.

| Mode | What you can use |
| --- | --- |
| Observe | FastAPI at http://localhost:8000/docs, Prometheus at http://localhost:9090, Grafana at http://localhost:3000, Jaeger at http://localhost:16686, Alertmanager at http://localhost:9093 |
| Kubernetes | A local kind cluster with two API replicas. Use the isolated kubeconfig at `.cache/kubeconfig`. |
| Airflow | Airflow at http://localhost:8080. Find the generated standalone sign-in details with `docker compose -f compose.airflow.yaml exec airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated`. Trigger `activity_training` in the UI. |
| Stop | Stop this workspace's Compose services and delete its kind cluster. Compose volumes persist. |

Use this request to produce a trace and increment the sample prediction counter.

```powershell
Invoke-RestMethod http://localhost:8000/predict -Method Post -ContentType application/json -Body '{"value":10}'
```

In Prometheus, try `up{job="activity-api"}` and `rate(predictions_total[1m])`. In Jaeger, search for the `activity-api` service. Grafana has Prometheus and Jaeger data sources preconfigured. The initial local Grafana sign-in is `admin` / `admin`.

For an SRE drill, run `docker compose stop api`, watch the `ActivityApiDown` alert in Prometheus, then run `docker compose start api` and confirm recovery. Use `kubectl rollout status`, `kubectl describe`, `kubectl logs`, and `kubectl rollout undo` for Kubernetes troubleshooting and rollbacks. Pass `--kubeconfig .cache/kubeconfig` to these commands.

## Claude API backup

Claude Code is installed on this laptop. If you still have Anthropic API credit, open `Activity.cmd` and run `.\Claude-Backup.ps1` from this folder. Paste your API key at the hidden prompt. The launcher uses it only for that process and clears it when you exit; it does not save the key in this repository. In Claude Code, run `/usage` to see this session's estimated cost. Check your actual remaining credit at [Claude Console Billing](https://platform.claude.com/settings/billing). API usage requires internet access and uses your credit; it does not increase your Codex limit. [Claude Code setup](https://code.claude.com/docs/en/setup) · [Cost tracking](https://code.claude.com/docs/en/costs)

For a quick, low cost test, run `.\Claude-Backup.ps1 --model haiku` and ask it to summarize `README.md`. For harder coding work, use `.\Claude-Backup.ps1 --model sonnet`. You can switch models inside Claude Code with `/model`.

## GitHub

The private `mlops_activity` repository is already initialized and configured as `origin`. During class, save your changes with `git add .`, `git commit -m "Describe your work"`, and `git push`. Check `git status` before committing so local data and credentials stay out of the repo. The CI workflow runs tests and builds the image. Pushing a version tag such as `v1.0.0` runs the GHCR publication workflow. GitHub pushes, hosted Actions, and GHCR require internet access.

## AWS

The AWS CLI and Agent Toolkit are installed for the `mlops-project` profile. The project's selected Region is `ap-southeast-2`. The Agent Toolkit connects through its `us-east-1` service endpoint. Run `aws sts get-caller-identity --profile mlops-project` to check access. If the session expires, run `aws login --region ap-southeast-2 --profile mlops-project` and complete the browser sign-in. Use `--profile mlops-project` and `--region ap-southeast-2` with project resource commands. AWS CLI sign-in credentials last 12 hours and can be renewed for up to 90 days without browser re-authentication. No AWS credentials are stored in this repository.

## Slack alerts

The default Observe mode routes alerts to the local Alertmanager UI. When you have a Slack incoming webhook, save its URL as the only line in the ignored `.cache/slack-webhook.txt` file. Set the channel label in `observability/alertmanager.slack.yaml` to the Slack channel linked to that webhook. Launch Observe with `-Slack` to send firing and resolved notifications. Use the SRE drill above to exercise the route. [Slack incoming webhooks](https://api.slack.com/messaging/webhooks)

## Hasura PromptQL

The activity shell includes the Hasura DDN CLI. The PromptQL Python SDK has a separate environment. Once you have a Hasura project with a connected data source, set `PROMPTQL_API_KEY` in your terminal. Set `PROMPTQL_BUILD_VERSION` if the project uses a specific build, and `PROMPTQL_API_BASE_URL` if it has a private endpoint. Query the project with the command below. The hosted service requires network access. [Hasura DDN CLI](https://hasura.io/docs/3.0/reference/cli/installation/) · [Hasura PromptQL SDK](https://github.com/hasura/promptql-python-sdk)

```powershell
.\.cache\promptql\Scripts\python.exe promptql_query.py 'Which tables can I query?'
```
