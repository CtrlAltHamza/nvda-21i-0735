# NVDA Market Intelligence

Individual MLOps open lab for roll number **21i-0735**. The [instructor specification](https://github.com/hammadmajeed/mlops_fall_26_open_lab) defines the replay and assessment contracts. This repository records each completed milestone in Git history.

## Current implementation

| Capability | Evidence |
| --- | --- |
| Historical data | NVDA-only OHLCV extraction and strict validation in `extract_nvda.py` and `src/data.py` |
| Data lineage | Two DVC revisions with packaged cache in `data/dvc-store`; latest snapshot has 1,259 sessions ending 2018-02-07 |
| Supervised model | Past-only features, chronological evaluation, and probability output in `src/model.py` |
| Experiments | Two genuine MLflow runs in `evidence/mlruns`; `nvda-v2` passed the Brier quality gate and is the serving model |
| Replay service | Authenticated polling, prediction or abstention, persistent receipts, agent evidence, drift checks, and retraining in `src/agent.py` |
| Inspection API | Operations dashboard at `/`, plus `/health`, `/ready`, `/prediction/latest`, `/agent/status`, and `/metrics` on port 8000 |
| Deployment | Python 3.12 container, Docker Compose with persistent `evidence/` mount, and verified GHCR publication |
| Monitoring | Prometheus scrape, three alert rules, and a provisioned six-panel Grafana dashboard |

The supplied `all_stocks_5yr.csv` is copied to the ignored `data/source/` folder on this workstation. Its SHA-256 is `6aea253cd19de60b568143991aaf1fa482456565c389205658d236e595e716cf`. The Git repository contains the two DVC cache objects needed to reproduce `data/nvda.csv` without that original multi-symbol file. The serving model and its hash, data revision, MLflow run, cutoff, and metrics are in `evidence/model-manifest.json`. `PLAN.md` and `DECISIONS.md` document the sequence and fixed policies.

## Start and inspect

Copy `.env.example` to `.env` and keep `.env` private. Offline mode needs no instructor credentials. The instructor supplies `MARKET_API_URL`, `MARKET_API_TOKEN`, and `SESSION_ID` for the later replay. Change `DATA_MODE` to `replay` when those values are available. The replay listener starts with the API process.

For the instructor's one-time cloud connection check, set a private `APP_SETUP_KEY` of at least 16 random characters in the runtime environment and open the service root page. Its dialog accepts the setup key, instructor HTTPS base URL, individual bearer token, and exact session ID. The service verifies the remote session identity before saving the connection in the persistent evidence volume and starting the replay listener. Restarting the container restores that connection automatically. The page rejects private-network and non-HTTPS URLs because the AWS instance must reach the instructor host over the public network. Share the setup key privately with the instructor and enter credentials only over an HTTPS browser connection. The setup page is unavailable when `APP_SETUP_KEY` is empty or replay is already configured.

```powershell
Copy-Item .env.example .env
docker compose up --build -d api
docker compose ps
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/ready
Invoke-RestMethod http://localhost:8000/agent/status
docker compose logs api
```

The local operations dashboard is available at http://localhost:8000/ and the API documentation at http://localhost:8000/docs. The dashboard refreshes health, agent state, serving-model quality, prediction, drift, validation, and retraining values every five seconds. Empty replay fields reflect the absence of an instructor session. `/prediction/latest` returns 404 until a prediction or abstention has been attempted. The replay agent stores raw snapshots and JSON Lines traces under persistent `evidence/runtime/`. That directory is ignored by Git. Never commit instructor tokens, Slack webhooks, or the live `.env`.

The image packages the current DVC data object at `/app/data/nvda.csv`, which is the same path used by container tests and offline training.

```powershell
make test
make train
docker compose down
```

`make test` runs pytest inside the container. `make train` records another offline experiment using the development NVDA snapshot. On Windows without Make, run `docker compose run --rm --no-deps api python -m pytest -q`. Restore the development dataset with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Linux-Python.ps1 -m dvc pull`.

## Replay behavior

In offline mode, the API serves the local model and does not contact the instructor. In replay mode, it polls `/v1/session` at the advertised interval. For each new OPEN event, it fetches `/v1/bars`, archives the received snapshot, verifies identity and OHLCV quality, checks drift, creates a probability or abstention, then persists and submits the exact envelope to `/v1/predictions` before the deadline. Duplicate polls and restarts reuse that envelope and its receipt. Operational events are queued separately for `/v1/agent-events`, so evidence delivery does not delay the forecast. Valid later bars settle prior outcomes. An authoritative repaired snapshot updates a previously settled outcome and its Brier loss. Drift can trigger retraining, measured quality checks, and an atomic serving-model promotion or rejection. The fixed thresholds and measured initial promotion are in `DECISIONS.md`. A shifted-volume replay test verified the drift event, retraining request, training start, quality decision, model decision, and accepted prediction receipt. The container suite passed 28 tests on 2026-12-05, including malformed, missing, duplicate, and out-of-order data, a repaired historical observation, and the guarded instructor connection.

## Local development tools

`Activity.cmd` opens the prepared shell. `Linux-Python.ps1` uses the existing Ubuntu Python environment for DVC, scikit-learn, MLflow, and tests. The folder is openable in VS Code. The repository retains the Docker Compose, Jaeger, and OpenTelemetry configuration used for local observability. Unused Airflow, Kubernetes, and PromptQL scaffolding was removed after the lab.

Start the project monitoring stack with `docker compose up -d --no-build`. The local endpoints are [Grafana dashboard](http://localhost:3000/d/nvda-market-intelligence/nvda-market-intelligence), [Prometheus](http://localhost:9090), [Alertmanager](http://localhost:9093), [Jaeger](http://localhost:16686), and [API metrics](http://localhost:8000/metrics). Prometheus returned `up{job="nvda-api"}=1`, Grafana's API found the provisioned dashboard, and `promtool check rules` validated all three alerts on 2026-12-05. The dashboard panels cover predictions, data validation, drift, retraining, event latency, and submission failures.

To enable Slack notifications, save the workspace's Incoming Webhook URL as one line in ignored `.cache/slack-webhook.txt`, then run `docker compose -f compose.yaml -f compose.slack.yaml up -d --no-build --pull never alertmanager`. The webhook's selected channel is used automatically. The URL is a secret and must stay out of Git. A controlled offline API stop caused `NvdaApiDown` to fire in Prometheus and arrive as an active alert in Alertmanager. Alertmanager reported Slack webhook notifications with zero delivery failures. The API was restarted and `/health` returned `ok`. The measured counters and verification scope are in `evidence/slack-delivery.json`.

The AWS CLI uses profile `mlops-project` and selected Region `ap-southeast-2`. Check access with `aws sts get-caller-identity --profile mlops-project`. If authentication expires, run `aws login --region ap-southeast-2 --profile mlops-project`. No AWS credentials belong in this repository.

### AWS demo deployment

The offline API was deployed on EC2 instance `i-0d3d5abf36006f9d4` in the selected Region `ap-southeast-2`. On 2026-12-05, the public checks returned `status=ok`, `roll_no=21i-0735`, `ready=true`, `model_version=nvda-v2`, and HTTP 200 for the API documentation. `/agent/status` returned `OFFLINE` because the instructor replay credentials have not been issued. The user also confirmed the documentation and health pages in their browser. The instance was then stopped at the user's request, so its previous public IP is no longer active. Restart it with `aws ec2 start-instances --instance-ids i-0d3d5abf36006f9d4 --region ap-southeast-2 --profile mlops-project`, then retrieve the new public IP with `aws ec2 describe-instances --instance-ids i-0d3d5abf36006f9d4 --query 'Reservations[0].Instances[0].PublicIpAddress' --output text --region ap-southeast-2 --profile mlops-project`.

The instance uses a `t3.small` Amazon Linux 2023 image, a 20 GiB gp3 root volume, and a dedicated security group `sg-052882811f511382a`. Port 80 exposes the API. The deployment bootstrap in `deploy/aws/user-data.sh` clones this public repository, builds the container, and mounts its evidence directory so runtime output persists on the instance volume. The SSH recovery key is stored only in ignored `.cache/`. Do not place instructor credentials in user data or Git. The current demo instance runs Prometheus and Grafana behind an Nginx proxy that CloudFront reaches on port 8080.

The AWS project was on its active Free plan with $100 credits at the time of deployment. The stopped instance no longer incurs instance-hour charges, while its 20 GiB root volume remains allocated and can consume credits. Terminating it deletes that volume and on-instance runtime evidence.

### Hosted instructor connection page

The current connection demo runs on EC2 instance `i-0726ec3ffea1a53fe` in `ap-southeast-2`. Open [the HTTPS connection page](https://d3rh09nvha84qw.cloudfront.net/connect) to view the one-time setup form. The 48-character setup key is kept locally in ignored `.cache/setup-key.txt` and was supplied to the instance through private deployment user data. On 2026-12-05, the page returned HTTP 200, `/health` returned the correct roll number, `/ready` returned `nvda-v2`, and an invalid setup key received HTTP 403 through CloudFront. The instructor has not yet supplied the live replay URL, token, or session, so a real connection has not been tested.

The hosted [operations dashboard](https://d3rh09nvha84qw.cloudfront.net/), [Grafana](https://d3rh09nvha84qw.cloudfront.net/grafana/), and [Prometheus](https://d3rh09nvha84qw.cloudfront.net/prometheus/) returned HTTP 200 through CloudFront on 2026-12-05. Grafana's provisioned dashboard is at [NVDA Market Intelligence](https://d3rh09nvha84qw.cloudfront.net/grafana/d/nvda-market-intelligence/nvda-market-intelligence). The root page links to these hosted tools; it uses localhost links only when opened locally.

CloudFront secures the browser connection, while the current CloudFront-to-EC2 origin uses HTTP. This deployment therefore demonstrates the form and API only. Enable HTTPS on the origin before entering real instructor bearer tokens. The EC2 public IP is dynamic, so stopping the instance also requires updating the CloudFront origin to its new hostname after restart. CloudFront distribution `E3NIQ9QG800PPA` provides the browser URL. The older offline demo instance remains stopped.

Claude Code is available as a separate backup coding assistant through `Claude-Backup.ps1`. It uses Anthropic API credit independently of Codex. The launcher requests the key at a hidden prompt and keeps it out of this repository.

## Git and evaluation evidence

Commits are authored as `CtrlAltHamza`. The initial plan, two data versions, two MLflow runs, model gate, replay service, image publication, monitoring, and Slack alert integration have separate commits. CI runs tests and builds the image on pushes. [Workflow run 47492072870](https://github.com/CtrlAltHamza/nvda-21i-0735/actions/runs/47492072870) passed its tests, image build, and registry push. The individualized challenge remains pending its prompt. The public repository is [CtrlAltHamza/nvda-21i-0735](https://github.com/CtrlAltHamza/nvda-21i-0735).

The publication workflow reruns tests and builds the image before pushing `ghcr.io/ctrlalthamza/nvda-21i-0735:sha-<commit-sha>`. Main-branch builds also update `:latest`; a `v*.*.*` tag publishes its matching version tag. GitHub's workflow token supplies registry access, so the repository contains no registry password.

## Architecture and evaluation

The API process starts the replay listener only when `DATA_MODE=replay`. Its market client polls the instructor API, and the evidence store writes snapshots, decisions, exact submission payloads, attempts, and receipts to the mounted `evidence/runtime/` directory. A separate single-worker training executor handles drift-triggered candidate training so prediction submission proceeds first. The serving manifest points to a hash-verified model artifact. Prometheus scrapes API metrics, Alertmanager routes alerts, and Grafana provisions the dashboard from repository files. CI tests the same container entry point used locally and publishes a versioned image.

The development dataset ends in 2018, so its held-out scores are historical estimates. Live replay skill and future outcomes are unknown until the instructor releases events. The service reports probabilities and can abstain on unsafe data or unavailable models. Model promotion uses the fixed quality gate in `DECISIONS.md`; it does not guarantee profitable or accurate future forecasts. Local runtime traces are persistent but excluded from Git because the instructor will collect them after replay.

`submission.json` lists the artifact locations and runnable commands. `prompts.jsonl` records actual AI requests, responses, decisions, and verification evidence in the JSON Lines format required by the instructor. `prompts.json` presents edited summaries of selected real requests for easier review and labels the original wording. `challenge.md` is pending the individualized prompt from the instructor. The final commit SHA must be submitted separately after all remaining work is pushed.
